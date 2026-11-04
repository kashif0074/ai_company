from config.llm_pool import ask
from config.settings import GROQ_KEYS

print('Keys loaded:', len(GROQ_KEYS))
for i in range(5):
    print(i + 1, ask('Reply with the single word: ok'))