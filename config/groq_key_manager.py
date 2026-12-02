"""Thread-safe Groq key rotation, cooldown, and request failover."""

import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from dotenv import load_dotenv
from groq import APIConnectionError, APITimeoutError, RateLimitError
from langchain_groq import ChatGroq

logger = logging.getLogger(__name__)

KEY_COUNT = 8
MODEL = 'openai/gpt-oss-120b'
DEFAULT_RATE_LIMIT_COOLDOWN = 65.0
DEFAULT_QUOTA_COOLDOWN = 6 * 60 * 60.0
DEFAULT_TRANSIENT_COOLDOWN = 2.0
MAX_TRANSIENT_COOLDOWN = 60.0
DEFAULT_QUEUE_TIMEOUT = 48 * 60 * 60.0
DEFAULT_GENERATION_TEMPERATURE = 0.45

_DURATION = re.compile(
    r'(?:(?P<hours>\d+(?:\.\d+)?)h)?'
    r'(?:(?P<minutes>\d+(?:\.\d+)?)m)?'
    r'(?:(?P<seconds>\d+(?:\.\d+)?)s)?'
)


class GroqKeyManagerError(RuntimeError):
    """Raised when no configured key can serve a request."""


def load_groq_key_slots() -> List[Tuple[int, str]]:
    """Load configured key slots without logging or returning them to callers."""
    load_dotenv()
    slots = []
    for slot in range(1, KEY_COUNT + 1):
        value = os.getenv('GROQ_API_KEY_' + str(slot))
        if value and value.strip():
            slots.append((slot, value.strip()))
    return slots


def load_groq_keys() -> List[str]:
    """Compatibility helper for legacy callers expecting configured key values."""
    return [secret for _, secret in load_groq_key_slots()]


class GroqKeyManager:
    def __init__(
        self,
        keys: Union[Sequence[str], Sequence[Tuple[int, str]]],
        model: str = MODEL,
        client_factory: Optional[Callable[[str, str], Any]] = None,
        rate_limit_cooldown: float = DEFAULT_RATE_LIMIT_COOLDOWN,
        quota_cooldown: float = DEFAULT_QUOTA_COOLDOWN,
        transient_cooldown: float = DEFAULT_TRANSIENT_COOLDOWN,
        max_transient_cooldown: float = MAX_TRANSIENT_COOLDOWN,
        queue_timeout: float = DEFAULT_QUEUE_TIMEOUT,
    ):
        self.model = model
        self._keys = self._normalize_keys(keys)
        self._client_factory = client_factory or self._make_client
        self._rate_limit_cooldown = rate_limit_cooldown
        self._quota_cooldown = quota_cooldown
        self._transient_cooldown = transient_cooldown
        self._max_transient_cooldown = max_transient_cooldown
        self._queue_timeout = queue_timeout
        self._condition = threading.Condition()
        self._next_index = 0
        self._states = {
            slot: {
                'blocked': False,
                'cooldown_until': 0.0,
                'in_flight': 0,
                'successes': 0,
                'failures': 0,
                'transient_failures': 0,
                'last_failure': None,
                'last_status_code': None,
                'last_used_at': None,
            }
            for slot, _ in self._keys
        }

    @staticmethod
    def _normalize_keys(keys: Union[Sequence[str], Sequence[Tuple[int, str]]]) -> List[Tuple[int, str]]:
        normalized = []
        for index, item in enumerate(keys, 1):
            if isinstance(item, tuple):
                slot, secret = item
            else:
                slot, secret = index, item
            if isinstance(secret, str) and secret.strip():
                normalized.append((int(slot), secret.strip()))
        return normalized

    def _make_client(self, api_key: str, model: str) -> Any:
        return ChatGroq(model=model, temperature=DEFAULT_GENERATION_TEMPERATURE, api_key=api_key,
                        max_retries=0, timeout=120)

    @staticmethod
    def _status_code(error: Exception) -> Optional[int]:
        value = getattr(error, 'status_code', None)
        if value is None:
            response = getattr(error, 'response', None)
            value = getattr(response, 'status_code', None)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _error_text(error: Exception) -> str:
        pieces = [str(error)]
        body = getattr(error, 'body', None)
        if body is not None:
            pieces.append(str(body))
        response = getattr(error, 'response', None)
        if response is not None:
            try:
                pieces.append(str(response.json()))
            except (TypeError, ValueError):
                pass
        return ' '.join(pieces).lower()

    @staticmethod
    def _headers(error: Exception) -> Any:
        response = getattr(error, 'response', None)
        return getattr(response, 'headers', {})

    @staticmethod
    def _duration(value: Any) -> Optional[float]:
        if value is None:
            return None
        text = str(value).strip().lower()
        try:
            return max(0.0, float(text))
        except ValueError:
            pass
        match = _DURATION.fullmatch(text)
        if not match or not any(match.groupdict().values()):
            return None
        return (
            float(match.group('hours') or 0) * 3600
            + float(match.group('minutes') or 0) * 60
            + float(match.group('seconds') or 0)
        )

    def _retry_after(self, error: Exception) -> Optional[float]:
        headers = self._headers(error)
        for name in ('retry-after', 'x-ratelimit-reset-requests', 'x-ratelimit-reset-tokens'):
            value = headers.get(name) if headers else None
            if value is None:
                continue
            seconds = self._duration(value)
            if seconds is not None and seconds > 0:
                return seconds
            if name == 'retry-after':
                try:
                    retry_at = parsedate_to_datetime(str(value))
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    seconds = (retry_at - datetime.now(timezone.utc)).total_seconds()
                    if seconds > 0:
                        return seconds
                except (TypeError, ValueError, OverflowError):
                    pass
        return None

    def _classify_failure(self, error: Exception, state: Dict[str, Any]) -> Tuple[str, Optional[float]]:
        status = self._status_code(error)
        text = self._error_text(error)
        retry_after = self._retry_after(error)
        quota_error = any(token in text for token in ('quota', 'per day', 'daily limit', 'usage limit', 'insufficient_quota'))

        if status == 429 or isinstance(error, RateLimitError):
            cooldown = retry_after
            if cooldown is None:
                cooldown = self._quota_cooldown if quota_error else self._rate_limit_cooldown
            return 'rate_limited', cooldown
        if status == 402 or (quota_error and status in (400, 403)):
            return 'quota_exhausted', retry_after or self._quota_cooldown
        if status in (401, 403):
            return 'invalid_or_unauthorized_key', None
        if (
            isinstance(error, (APITimeoutError, APIConnectionError, TimeoutError, ConnectionError))
            or status in (408, 425)
            or (status is not None and status >= 500)
        ):
            state['transient_failures'] += 1
            exponent = min(state['transient_failures'] - 1, 8)
            cooldown = retry_after or min(
                self._transient_cooldown * (2 ** exponent), self._max_transient_cooldown)
            return 'temporary_api_failure', cooldown
        return 'request_failed', None

    def _acquire_key(self, request_id: str, deadline: float) -> Tuple[int, str]:
        with self._condition:
            while True:
                now = time.monotonic()
                count = len(self._keys)
                for step in range(count):
                    index = (self._next_index + step) % count
                    slot, secret = self._keys[index]
                    state = self._states[slot]
                    if not state['blocked'] and state['cooldown_until'] <= now:
                        state['in_flight'] += 1
                        state['last_used_at'] = time.time()
                        self._next_index = (index + 1) % count
                        return slot, secret

                active = [self._states[slot] for slot, _ in self._keys if not self._states[slot]['blocked']]
                if not active:
                    raise GroqKeyManagerError(
                        'All configured Groq key slots are blocked. Check the key configuration and provider account.'
                    )

                queue_remaining = deadline - now
                if queue_remaining <= 0:
                    raise GroqKeyManagerError(
                        'Groq request timed out while queued for an available key slot. '
                        'The original prompt was not changed; retry when provider capacity is available.'
                    )
                next_ready = min(state['cooldown_until'] for state in active)
                wait_seconds = min(max(0.1, next_ready - now), queue_remaining)
                logger.warning(
                    'Groq request %s queued; configured key slots are cooling down for at least %.3f seconds.',
                    request_id, wait_seconds)
                self._condition.wait(timeout=wait_seconds)

    def ask(self, prompt: str) -> Any:
        """Send the unchanged prompt, rotating keys and queueing during cooldowns."""
        if not self._keys:
            raise GroqKeyManagerError('No Groq API keys are configured in GROQ_API_KEY_1 through GROQ_API_KEY_8.')

        request_id = uuid.uuid4().hex[:12]
        deadline = time.monotonic() + self._queue_timeout
        while True:
            slot, secret = self._acquire_key(request_id, deadline)
            state = self._states[slot]
            try:
                response = self._client_factory(secret, self.model).invoke(prompt)
                content = response.content
            except Exception as error:
                status_code = self._status_code(error)
                with self._condition:
                    state['in_flight'] -= 1
                    state['failures'] += 1
                    category, cooldown = self._classify_failure(error, state)
                    state['last_failure'] = category
                    state['last_status_code'] = status_code
                    if category == 'invalid_or_unauthorized_key':
                        state['blocked'] = True
                    elif cooldown is not None:
                        state['cooldown_until'] = time.monotonic() + max(0.1, cooldown)
                    else:
                        self._condition.notify_all()

                    if category in ('rate_limited', 'quota_exhausted', 'temporary_api_failure',
                                    'invalid_or_unauthorized_key'):
                        logger.warning(
                            'Groq request %s failed on key slot %d (%s, HTTP %s); switching or queuing.',
                            request_id, slot, category, status_code or 'n/a')
                    else:
                        logger.error(
                            'Groq request %s failed on key slot %d (%s, HTTP %s); request will not be retried.',
                            request_id, slot, category, status_code or 'n/a')
                    self._condition.notify_all()

                if category == 'request_failed':
                    detail = 'HTTP %d' % status_code if status_code is not None else type(error).__name__
                    raise GroqKeyManagerError(
                        'Groq rejected the request (%s); it was not retried.' % detail
                    ) from None
                continue

            with self._condition:
                state['in_flight'] -= 1
                state['successes'] += 1
                if not state['blocked'] and state['cooldown_until'] <= time.monotonic():
                    state['transient_failures'] = 0
                    state['last_failure'] = None
                    state['last_status_code'] = None
                self._condition.notify_all()
            logger.info('Groq request %s completed with key slot %d.', request_id, slot)
            return content

    def status(self) -> Dict[str, Dict[str, Any]]:
        """Return safe operational metrics without exposing configured key values."""
        now = time.monotonic()
        with self._condition:
            result = {}
            for slot, _ in self._keys:
                state = self._states[slot]
                remaining = max(0.0, state['cooldown_until'] - now)
                status = 'blocked' if state['blocked'] else 'cooldown' if remaining else (
                    'in_flight' if state['in_flight'] else 'available')
                result['key-%d' % slot] = {
                    'status': status,
                    'cooldown_seconds': round(remaining, 1),
                    'in_flight': state['in_flight'],
                    'successes': state['successes'],
                    'failures': state['failures'],
                    'last_failure': state['last_failure'],
                    'last_status_code': state['last_status_code'],
                    'last_used_at': state['last_used_at'],
                }
            return result
