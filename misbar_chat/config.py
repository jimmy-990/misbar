"""Settings. Real environment variables win; a local .env file (gitignored) fills the gaps."""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv(path: str) -> None:
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


_load_dotenv(os.path.join(ROOT, ".env"))


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_BASE_URL = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "openai/gpt-oss-120b")
# tried in order when the main model is rate limited or failing (comma separated; empty = no fallback).
# On Groq's free tier each model has its OWN per-minute token limit, so a chain of models multiplies capacity.
CHAT_FALLBACK_MODELS = [m.strip() for m in os.environ.get("CHAT_FALLBACK_MODELS", "qwen/qwen3.8-27b,openai/gpt-oss-20b").split(",") if m.strip()]
CHAT_FALLBACK_MODEL = ",".join(CHAT_FALLBACK_MODELS)
CHAT_MAX_WAIT_S = _int("CHAT_MAX_WAIT_S", 12)          # wait this long at most for a rate limit to clear
CHAT_TIMEOUT_S = _int("CHAT_TIMEOUT_S", 45)
CHAT_MAX_ROUNDS = _int("CHAT_MAX_ROUNDS", 5)          # tool-call rounds per question
CHAT_MAX_HISTORY = _int("CHAT_MAX_HISTORY", 10)       # previous messages sent back to the model
CHAT_RATE_PER_10MIN = _int("CHAT_RATE_PER_10MIN", 30)  # questions per user per 10 minutes
CHAT_LOG = os.environ.get("CHAT_LOG", "1") == "1"     # one line per question in the server console

PERSONA_PATH = os.environ.get("CHAT_PERSONA", os.path.join(HERE, "persona.md"))
KNOWLEDGE_DIR = os.environ.get("CHAT_KNOWLEDGE_DIR", os.path.join(ROOT, "knowledge"))
FONTS_DIR = os.path.join(HERE, "fonts")


def llm_enabled() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", GROQ_API_KEY))
