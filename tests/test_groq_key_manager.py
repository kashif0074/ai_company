import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from config.groq_key_manager import GroqKeyManager, GroqKeyManagerError, load_groq_key_slots


class FakeError(Exception):
    def __init__(self, status_code, message, headers=None):
        super().__init__(message)
        self.status_code = status_code
        self.body = {'error': {'message': message}}
        self.response = SimpleNamespace(
            status_code=status_code,
            headers=headers or {},
            json=lambda: self.body,
        )


class FakeResponse:
    def __init__(self, content):
        self.content = content


class ScriptedFactory:
    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.calls = []

    def __call__(self, secret, _model):
        factory = self

        class FakeClient:
            def invoke(self, prompt):
                factory.calls.append((secret, prompt))
                outcome = factory.outcomes[secret].pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return FakeResponse(outcome)

        return FakeClient()


class GroqKeyManagerTests(unittest.TestCase):
    def make_manager(self, keys, outcomes, **options):
        factory = ScriptedFactory(outcomes)
        return GroqKeyManager(keys, client_factory=factory, **options), factory

    def test_rotates_after_rate_limit_without_logging_secrets(self):
        first, second = 'secret-key-one', 'secret-key-two'
        manager, factory = self.make_manager(
            [first, second],
            {first: [FakeError(429, 'rate limit exceeded')], second: ['done']},
            rate_limit_cooldown=10,
        )

        with self.assertLogs('config.groq_key_manager', level='WARNING') as logs:
            self.assertEqual(manager.ask('preserve this prompt'), 'done')

        self.assertEqual([secret for secret, _ in factory.calls], [first, second])
        self.assertTrue(all(prompt == 'preserve this prompt' for _, prompt in factory.calls))
        self.assertNotIn(first, '\n'.join(logs.output))
        self.assertNotIn(second, '\n'.join(logs.output))
        status = manager.status()
        self.assertEqual(status['key-1']['status'], 'cooldown')
        self.assertEqual(status['key-2']['successes'], 1)
        self.assertNotIn(first, repr(status))

    def test_uses_all_eight_configured_keys_in_order(self):
        keys = ['rotation-secret-%d' % i for i in range(1, 9)]
        outcomes = {
            key: ([FakeError(429, 'rate limit exceeded')] if index < 7 else ['completed'])
            for index, key in enumerate(keys)
        }
        manager, factory = self.make_manager(keys, outcomes, rate_limit_cooldown=30)

        self.assertEqual(manager.ask('full rotation'), 'completed')
        self.assertEqual([secret for secret, _ in factory.calls], keys)

    def test_honors_provider_retry_after_for_quota_exhaustion(self):
        first, second = 'quota-secret-one', 'quota-secret-two'
        manager, _factory = self.make_manager(
            [first, second],
            {
                first: [FakeError(402, 'insufficient_quota', {'retry-after': '2s'})],
                second: ['completed'],
            },
            quota_cooldown=3600,
        )

        self.assertEqual(manager.ask('quota retry'), 'completed')
        self.assertGreaterEqual(manager.status()['key-1']['cooldown_seconds'], 1.8)

    def test_retries_timeout_on_next_key_with_original_prompt(self):
        first, second = 'timeout-key-one', 'timeout-key-two'
        manager, factory = self.make_manager(
            [first, second],
            {first: [TimeoutError('request timed out')], second: ['recovered']},
            transient_cooldown=0.01,
        )

        self.assertEqual(manager.ask('unchanged user request'), 'recovered')
        self.assertEqual([secret for secret, _ in factory.calls], [first, second])
        self.assertEqual({prompt for _, prompt in factory.calls}, {'unchanged user request'})
        self.assertEqual(manager.status()['key-1']['last_failure'], 'temporary_api_failure')

    def test_queues_until_a_rate_limited_key_cools_down(self):
        first, second = 'queued-key-one', 'queued-key-two'
        manager, factory = self.make_manager(
            [first, second],
            {
                first: [FakeError(429, 'rate limit exceeded'), 'ready'],
                second: [FakeError(429, 'rate limit exceeded')],
            },
            rate_limit_cooldown=0.01,
            queue_timeout=0.5,
        )

        self.assertEqual(manager.ask('queued prompt'), 'ready')
        self.assertEqual([secret for secret, _ in factory.calls], [first, second, first])

    def test_auth_failures_block_keys_and_report_without_secret_values(self):
        first, second = 'invalid-key-one', 'invalid-key-two'
        manager, _factory = self.make_manager(
            [first, second],
            {
                first: [FakeError(401, 'invalid api key')],
                second: [FakeError(401, 'invalid api key')],
            },
        )

        with self.assertRaises(GroqKeyManagerError) as caught:
            manager.ask('prompt')

        self.assertIn('blocked', str(caught.exception))
        self.assertNotIn(first, str(caught.exception))
        self.assertNotIn(second, str(caught.exception))
        self.assertEqual(manager.status()['key-1']['status'], 'blocked')
        self.assertEqual(manager.status()['key-2']['status'], 'blocked')

    def test_non_retryable_request_error_is_sanitized_and_not_repeated(self):
        secret = 'never-display-this-key'
        manager, factory = self.make_manager(
            [secret],
            {secret: [FakeError(400, 'invalid request containing private details')]},
        )

        with self.assertRaises(GroqKeyManagerError) as caught:
            manager.ask('invalid prompt')

        self.assertIn('HTTP 400', str(caught.exception))
        self.assertNotIn(secret, str(caught.exception))
        self.assertNotIn('private details', str(caught.exception))
        self.assertEqual(len(factory.calls), 1)

    def test_queue_timeout_is_bounded_and_does_not_repeat_the_same_cooling_keys(self):
        first, second = 'cooling-key-one', 'cooling-key-two'
        manager, factory = self.make_manager(
            [first, second],
            {
                first: [FakeError(429, 'rate limit exceeded')],
                second: [FakeError(429, 'rate limit exceeded')],
            },
            rate_limit_cooldown=1,
            queue_timeout=0.02,
        )

        with self.assertRaisesRegex(GroqKeyManagerError, 'timed out while queued'):
            manager.ask('still preserved')

        self.assertEqual([secret for secret, _ in factory.calls], [first, second])

    def test_in_flight_success_does_not_clear_another_calls_cooldown(self):
        secret = 'concurrent-secret'
        first_started = threading.Event()
        release_first = threading.Event()
        call_lock = threading.Lock()
        calls = [0]

        def factory(_secret, _model):
            class BlockingClient:
                def invoke(self, _prompt):
                    with call_lock:
                        calls[0] += 1
                        call_number = calls[0]
                    if call_number == 1:
                        first_started.set()
                        if not release_first.wait(1):
                            raise TimeoutError('test did not release first request')
                        return FakeResponse('first succeeded')
                    raise FakeError(429, 'rate limit exceeded')

            return BlockingClient()

        manager = GroqKeyManager(
            [secret],
            client_factory=factory,
            rate_limit_cooldown=10,
            queue_timeout=0.02,
        )
        result = []
        first_thread = threading.Thread(target=lambda: result.append(manager.ask('first prompt')))
        first_thread.start()
        self.assertTrue(first_started.wait(1))

        with self.assertRaisesRegex(GroqKeyManagerError, 'timed out while queued'):
            manager.ask('second prompt')

        release_first.set()
        first_thread.join(timeout=1)
        self.assertFalse(first_thread.is_alive())
        self.assertEqual(result, ['first succeeded'])
        self.assertEqual(manager.status()['key-1']['status'], 'cooldown')

    def test_loads_all_eight_slots_without_compressing_slot_identifiers(self):
        environment = {'GROQ_API_KEY_%d' % i: 'test-secret-%d' % i for i in range(1, 9)}
        with patch('config.groq_key_manager.load_dotenv'), patch.dict(os.environ, environment):
            slots = load_groq_key_slots()

        self.assertEqual([slot for slot, _ in slots], list(range(1, 9)))
        self.assertEqual(len(slots), 8)


if __name__ == '__main__':
    unittest.main()
