"""Business logic: validation, chunking, caching, provider fallback and history (SQLite)."""
import re
import sqlite3
import threading
import time
from collections import defaultdict, deque

import languages
from providers import ProviderError

MAX_CHARS = 20000
BATCH_ITEMS, BATCH_CHARS, SEGMENT_LIMIT = 25, 4500, 2000


class ValidationError(ValueError):
    pass


class AllProvidersFailed(Exception):
    pass


def split_text(text, limit=SEGMENT_LIMIT):
    """Split text into [(segment, separator_after)] on line breaks, then sentences, then hard cuts.
    Lets us translate long documents while keeping their paragraph structure."""
    pieces = []
    parts = re.split(r"(\n+)", text)
    for i in range(0, len(parts), 2):
        seg = parts[i]
        sep = parts[i + 1] if i + 1 < len(parts) else ""
        subs = [seg] if len(seg) <= limit else _split_long(seg, limit)
        for j, s in enumerate(subs):
            pieces.append((s, sep if j == len(subs) - 1 else " "))
    return pieces


def _split_long(seg, limit):
    out, cur = [], ""
    for sentence in re.split(r"(?<=[.!?\u0964\u3002])\s+", seg):
        while len(sentence) > limit:  # no punctuation at all: hard cut
            if cur:
                out.append(cur)
                cur = ""
            out.append(sentence[:limit])
            sentence = sentence[limit:]
        if len(cur) + len(sentence) + 1 > limit and cur:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out


def make_batches(segments):
    """Group translatable segments into API-sized batches (item count and character caps)."""
    batches, cur, size = [], [], 0
    for idx, text in segments:
        if cur and (len(cur) >= BATCH_ITEMS or size + len(text) > BATCH_CHARS):
            batches.append(cur)
            cur, size = [], 0
        cur.append((idx, text))
        size += len(text)
    if cur:
        batches.append(cur)
    return batches


class SlidingWindowLimiter:
    def __init__(self, limit=30, window=60, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.hits = defaultdict(deque)

    def allow(self, key):
        now, q = self.clock(), self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


RATE_LIMIT_HINTS = ("too many requests", "429", "rate limit", "quota", "limit reached", "blocked")


class TranslationService:
    def __init__(self, providers, db_path=":memory:", clock=time.monotonic, cooldown=120):
        self.providers = providers  # priority order
        self.clock, self.cooldown, self._blocked = clock, cooldown, {}
        self._lock = threading.Lock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT DEFAULT CURRENT_TIMESTAMP,
            source TEXT, target TEXT, text TEXT, result TEXT, provider TEXT, detected TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_lookup ON history (text, source, target)")
        self.db.commit()

    # ---- helpers ----
    def status(self):
        return [{"name": p.name, "label": p.label, "configured": p.configured()} for p in self.providers]

    def _order(self, preferred):
        """Engines that recently rate-limited us go last (we stop hammering them, which only prolongs a block)."""
        now = self.clock()
        usable = [p for p in self.providers if p.configured()]
        ready = [p for p in usable if self._blocked.get(p.name, 0) <= now]
        cooling = [p for p in usable if p not in ready]
        first = [p for p in ready if p.name == preferred]
        return first + [p for p in ready if p.name != preferred] + cooling

    @staticmethod
    def validate(text, source, target):
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("Please enter some text to translate.")
        if len(text) > MAX_CHARS:
            raise ValidationError(f"Text is too long ({len(text)} characters). Limit is {MAX_CHARS}.")
        if not languages.is_valid(source, allow_auto=True):
            raise ValidationError(f"Unsupported source language: {source}")
        if not languages.is_valid(target):
            raise ValidationError(f"Unsupported target language: {target}")

    # ---- main operations ----
    def translate(self, text, source="auto", target="en", provider=None, use_cache=True):
        self.validate(text, source, target)
        text = text.replace("\r\n", "\n").strip()
        if source == target:
            return {"translation": text, "detected_source": source, "provider": "none", "cached": False}
        if use_cache:
            hit = self._cache_get(text, source, target)
            if hit:
                return {"translation": hit["result"], "detected_source": hit["detected"],
                        "provider": hit["provider"], "cached": True}
        order = self._order(provider)
        if not order:
            raise AllProvidersFailed("No translation provider is available.")
        errors = []
        for p in order:
            try:
                result, detected = self._translate_with(p, text, source, target)
            except ProviderError as exc:
                errors.append(f"{p.label}: {exc}")
                if any(h in str(exc).lower() for h in RATE_LIMIT_HINTS):
                    self._blocked[p.name] = self.clock() + self.cooldown
                continue
            self._history_add(source, target, text, result, p.name, detected)
            return {"translation": result, "detected_source": detected, "provider": p.name, "cached": False}
        raise AllProvidersFailed(
            "All translation engines failed. If this mentions 'too many requests' or a limit, wait a few minutes "
            "or add an API key in .env (see README). Details: " + " | ".join(errors))

    def _translate_with(self, provider, text, source, target):
        pieces = split_text(text)
        todo = [(i, s) for i, (s, _) in enumerate(pieces) if s.strip()]
        out, detected = {}, None
        for batch in make_batches(todo):
            translated, det = provider.translate_many([t for _, t in batch], source, target)
            if len(translated) != len(batch):
                raise ProviderError("provider returned an unexpected number of results")
            detected = detected or det
            for (i, _), t in zip(batch, translated):
                out[i] = t
        result = "".join((out.get(i, s)) + sep for i, (s, sep) in enumerate(pieces))
        return result.strip(), detected

    def detect(self, text):
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("Please enter some text.")
        errors = []
        for p in self._order(None):
            try:
                code, conf = p.detect(text[:1000])
                return {"language": code, "name": languages.LANGUAGES.get(code, code), "confidence": conf,
                        "provider": p.name}
            except ProviderError as exc:
                errors.append(f"{p.label}: {exc}")
        raise AllProvidersFailed(" | ".join(errors))

    # ---- SQLite history / cache ----
    def _cache_get(self, text, source, target):
        with self._lock:
            row = self.db.execute("SELECT * FROM history WHERE text=? AND source=? AND target=? ORDER BY id DESC LIMIT 1",
                                  (text, source, target)).fetchone()
        return dict(row) if row else None

    def _history_add(self, source, target, text, result, provider, detected):
        with self._lock:
            self.db.execute("INSERT INTO history (source,target,text,result,provider,detected) VALUES (?,?,?,?,?,?)",
                            (source, target, text, result, provider, detected))
            self.db.commit()

    def history(self, limit=30):
        with self._lock:
            rows = self.db.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (max(1, min(limit, 200)),))
            return [dict(r) for r in rows]

    def clear_history(self):
        with self._lock:
            self.db.execute("DELETE FROM history")
            self.db.commit()
