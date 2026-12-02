from config.groq_key_manager import MODEL, load_groq_keys

GROQ_KEYS = load_groq_keys()
MAX_ATTEMPTS = 4

__all__ = ['GROQ_KEYS', 'MODEL', 'MAX_ATTEMPTS']