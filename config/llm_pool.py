import time
from groq import RateLimitError
from langchain_groq import ChatGroq
from config.settings import GROQ_KEYS, MODEL

cooldown = {}   # key index -> time when it can be used again
current = 0     # key we used last

def _make(i):
    return ChatGroq(model=MODEL, temperature=0, api_key=GROQ_KEYS[i], max_retries=0)

def ask(prompt):
    global current
    n = len(GROQ_KEYS)
    if n == 0:
        raise RuntimeError('No Groq keys found. Check your .env file.')

    for _ in range(n * 3):
        now = time.time()
        for step in range(n):
            i = (current + step) % n
            if cooldown.get(i, 0) <= now:
                break
        else:
            wait = min(cooldown.values()) - now
            print('All keys limited. Waiting', int(wait), 'seconds...')
            time.sleep(max(wait, 1))
            continue

        try:
            current = i
            return _make(i).invoke(prompt).content
        except RateLimitError as e:
            msg = str(e).lower()
            # daily limit: rest this key for hours; per-minute limit: about a minute
            cooldown[i] = time.time() + (6 * 3600 if 'per day' in msg else 65)
            print('Key', i + 1, 'limited. Switching to the next key.')

    raise RuntimeError('All keys exhausted.')