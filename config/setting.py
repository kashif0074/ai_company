import os
from dotenv import load_dotenv

load_dotenv()

GROQ_KEYS = [os.getenv('GROQ_API_KEY_' + str(i)) for i in range(1, 5)]
GROQ_KEYS = [k for k in GROQ_KEYS if k]   # drop empty slots

MODEL = 'openai/gpt-oss-120b'   # check current names in the Groq console
MAX_ATTEMPTS = 4