"""Service config sourced from environment."""
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


DJANGO_INTERNAL_URL = env("DJANGO_INTERNAL_URL", "http://django:8000")
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
SERPER_API_KEY = env("SERPER_API_KEY", "")
