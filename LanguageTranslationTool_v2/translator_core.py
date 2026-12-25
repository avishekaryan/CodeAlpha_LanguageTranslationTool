"""Translation logic for the desktop app (no GUI). Uses translate_api.py (official APIs via .env keys)."""
import json
import os
import tempfile
from datetime import datetime

from translate_api import MAX_CHARS, get_languages, translate_text

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history.json")

# Languages gTTS can speak
TTS_LANGS = {"en", "hi", "ne", "es", "fr", "de", "it", "pt", "ru", "ja", "ko", "zh-CN", "ar", "bn", "ta", "te", "ur"}


def translate(text, source, target, backend=None):
    """Translate and return only the text (raises ValueError / RuntimeError)."""
    return translate_text(text, source, target)[0]


def translate_with_fallback(text, source, target):
    """Returns (result, engine_name_used). The app calls this."""
    return translate_text(text, source, target)


def speak(text, lang_code):
    """Create an MP3 with gTTS and open it with the system player."""
    from gtts import gTTS
    if lang_code not in TTS_LANGS:
        raise ValueError(f"Text-to-speech is not available for '{lang_code}'.")
    path = os.path.join(tempfile.gettempdir(), "translation_tts.mp3")
    gTTS(text=text, lang=lang_code).save(path)
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif os.uname().sysname == "Darwin":
        os.system(f'open "{path}"')
    else:
        os.system(f'xdg-open "{path}" >/dev/null 2>&1 &')
    return path


def load_history(path=HISTORY_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def add_history(entry, path=HISTORY_FILE, limit=50):
    items = load_history(path)
    items.insert(0, {**entry, "time": datetime.now().strftime("%Y-%m-%d %H:%M")})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items[:limit], f, ensure_ascii=False, indent=2)


def clear_history(path=HISTORY_FILE):
    if os.path.exists(path):
        os.remove(path)
