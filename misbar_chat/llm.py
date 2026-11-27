"""Groq chat-completions client (OpenAI-compatible wire format), Python standard library only.

Swapping provider later = rewriting this one file (keep `chat()`'s inputs and outputs).
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import config


class LLMError(Exception):
    """kind: no_key | rate_limit | auth | timeout | bad_request | server | network"""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail

    @property
    def message_ar(self) -> str:
        return {
            "no_key": "المساعد الذكي غير مفعّل على هذا الخادم (ما فيه مفتاح GROQ_API_KEY).",
            "rate_limit": "وصلنا حد الاستخدام المسموح لمزود الذكاء الاصطناعي حاليًا. جرّب بعد شوي، أو استخدم الاختصارات تحت.",
            "auth": "مفتاح مزود الذكاء الاصطناعي غير صالح. راجعوا GROQ_API_KEY.",
            "timeout": "مزود الذكاء الاصطناعي تأخر في الرد. جرّب مرة ثانية.",
        }.get(self.kind, "تعذر الوصول لمزود الذكاء الاصطناعي حاليًا. جرّب مرة ثانية أو استخدم الاختصارات تحت.")


# last rate-limit headers seen (shown on /api/chat/status, useful while testing the free tier)
LIMITS: dict = {}
_LOCK = threading.Lock()
_THINK = re.compile(r"<think>.*?</think>", re.S)
_RAW_CALL = re.compile(r"<tool_call>|<function=|\"name\"\s*:\s*\"(facility_status|analytics_report|root_cause|list_facilities)\"")


def _extras(model: str) -> dict:
    if model.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "medium"}   # "low" invented operational advice more often in testing
    if model.startswith("qwen/"):
        return {"reasoning_format": "hidden"}
    return {}


def _post(model: str, payload: dict, extras: bool = True) -> dict:
    key = config.GROQ_API_KEY or __import__("os").environ.get("GROQ_API_KEY", "")
    if not key:
        raise LLMError("no_key")
    body = {"model": model, **payload, **(_extras(model) if extras else {})}
    req = urllib.request.Request(
        config.GROQ_BASE_URL + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "misbar-chat/1.0"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=config.CHAT_TIMEOUT_S) as r:
            with _LOCK:
                LIMITS.update({k.lower(): v for k, v in r.headers.items() if k.lower().startswith("x-ratelimit")})
                LIMITS["model"] = model
                LIMITS["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")[:800]
        try:
            err = json.loads(raw).get("error", {})
        except Exception:
            err = {"message": raw}
        msg = str(err.get("message", ""))
        code = str(err.get("code", ""))
        if e.code == 429:
            raise LLMError("rate_limit", msg)
        if e.code in (401, 403):
            raise LLMError("auth", msg)
        if e.code == 400 and extras and ("reasoning" in msg or "property" in msg or "unsupported" in msg.lower()):
            return _post(model, payload, extras=False)   # model does not accept the reasoning knob
        if e.code == 400 and code == "tool_use_failed":
            raise LLMError("tool_use_failed", msg)
        if e.code >= 500:
            raise LLMError("server", f"{e.code} {msg}")
        raise LLMError("bad_request", f"{e.code} {code} {msg}")
    except (TimeoutError, urllib.error.URLError) as e:
        if "timed out" in str(e).lower() or isinstance(e, TimeoutError):
            raise LLMError("timeout", str(e))
        raise LLMError("network", str(e))


# model -> unix time until which it is rate limited (from Groq's "Please try again in 37.1s")
COOLDOWN: dict = {}
_WAIT = re.compile(r"try again in (?:(\d+)m)?([\d.]+)s")


def _cooldown_from(detail: str) -> float:
    m = _WAIT.search(detail or "")
    return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 20.0


def _models() -> list[str]:
    out = []
    for m in [config.CHAT_MODEL] + config.CHAT_FALLBACK_MODELS:
        if m and m not in out:
            out.append(m)
    return out


def chat(messages: list[dict], tools: list[dict] | None = None, max_tokens: int = 1400) -> dict:
    """-> {"message": {...assistant message...}, "model": str, "usage": {...}}

    Walks the model chain (CHAT_MODEL, then CHAT_FALLBACK_MODELS), skipping models that are cooling down
    after a rate limit. If every model is cooling down for at most CHAT_MAX_WAIT_S, waits and retries once.
    """
    payload = {"messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    last = None
    for pass_no in range(2):
        now = time.time()
        ready = [m for m in _models() if COOLDOWN.get(m, 0) <= now]
        if not ready:
            wait = min(COOLDOWN.get(m, 0) for m in _models()) - now
            if pass_no == 0 and wait <= config.CHAT_MAX_WAIT_S:
                time.sleep(max(0.0, wait) + 0.3)
                continue
            raise LLMError("rate_limit", f"all models cooling down ({wait:.0f}s)")
        for m in ready:
            for attempt in range(2):
                try:
                    out = _post(m, payload)
                    msg = out["choices"][0]["message"]
                    if msg.get("content"):
                        msg["content"] = _THINK.sub("", msg["content"]).strip()
                        if not msg.get("tool_calls") and _RAW_CALL.search(msg["content"]):
                            # model wrote a tool call as plain text: treat as a broken call, try the next model
                            raise LLMError("tool_use_failed", "raw tool-call text in content")
                    msg.pop("reasoning", None)
                    return {"message": msg, "model": m, "usage": out.get("usage", {})}
                except LLMError as e:
                    last = e
                    if e.kind in ("no_key", "auth", "bad_request"):
                        raise
                    if e.kind == "rate_limit":
                        COOLDOWN[m] = time.time() + _cooldown_from(e.detail)
                        break
                    if attempt == 0 and e.kind != "tool_use_failed":
                        time.sleep(0.6)
                        continue
                    break      # second failure (or a broken tool call): next model
        if last and last.kind != "rate_limit":
            break
    raise last or LLMError("server", "no model answered")
