"""Translation through real APIs, shared by the desktop apps.

Engine order:  Google Cloud Translation API (if GOOGLE_API_KEY)  ->  Microsoft Translator API (if MICROSOFT_KEY)
               ->  MyMemory (free)  ->  free Google web endpoint.
Keys are read from a file called .env next to this script (see .env.example)."""
import os
import time

import languages
from providers import FreeProvider, GoogleCloudProvider, MicrosoftProvider, MyMemoryProvider, ProviderError

MAX_CHARS = 4500
COOLDOWN = 120
_blocked = {}


def _load_env():
    """Tiny .env reader (no extra package needed). Lines look like KEY=value."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def providers():
    _load_env()
    return [GoogleCloudProvider(os.getenv("GOOGLE_API_KEY", "")),
            MicrosoftProvider(os.getenv("MICROSOFT_KEY", ""), os.getenv("MICROSOFT_REGION", "global")),
            MyMemoryProvider(os.getenv("MYMEMORY_EMAIL", "")),
            FreeProvider()]


def get_languages():
    """{'english': 'en', 'nepali': 'ne', ...}"""
    return {name.lower(): code for code, name in languages.LANGUAGES.items()}


def translate_text(text, source, target, provider_list=None, clock=time.monotonic):
    """Return (translation, engine_name). Raises ValueError for bad input, RuntimeError if every engine fails."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Please enter some text to translate.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Text too long ({len(text)} characters). Limit is {MAX_CHARS}.")
    if source == target:
        return text, "none"
    plist = [p for p in (provider_list or providers()) if p.configured()]
    now = clock()
    ordered = [p for p in plist if _blocked.get(p.name, 0) <= now] + [p for p in plist if _blocked.get(p.name, 0) > now]
    errors = []
    for p in ordered:
        try:
            out, _ = p.translate_many([text], source, target)
            return out[0], p.name
        except ProviderError as exc:
            errors.append(f"{p.label}: {exc}")
            if any(h in str(exc).lower() for h in ("too many requests", "429", "limit", "quota")):
                _blocked[p.name] = now + COOLDOWN
    raise RuntimeError("All translation engines failed. If it says 'too many requests', wait a few minutes or add an API "
                       "key to the .env file. Details: " + " | ".join(errors))
