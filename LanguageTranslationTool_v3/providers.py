"""Translation back-ends behind one interface.

GoogleCloudProvider  - official Google Cloud Translation API (Basic v2, REST)
MicrosoftProvider    - official Microsoft Azure AI Translator API (v3.0, REST)
FreeProvider         - keyless fallback via the Google Translate web endpoint (deep-translator)
"""
import time

import requests

from languages import FROM_MICROSOFT, TO_MICROSOFT


class ProviderError(Exception):
    """Raised when a provider cannot complete a request."""


def _request(method, url, retries=2, **kwargs):
    """HTTP call with timeout and retry/backoff on rate limit (429) and server errors (5xx)."""
    kwargs.setdefault("timeout", 10)
    last = None
    for attempt in range(retries + 1):
        try:
            resp = getattr(requests, method)(url, **kwargs)
        except requests.RequestException as exc:
            last = f"network error: {exc}"
        else:
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code}"
            else:
                return resp
        if attempt < retries:
            time.sleep(0.5 * (2 ** attempt))
    raise ProviderError(last or "request failed")


def _langdetect(text):
    try:
        from langdetect import detect_langs
        best = detect_langs(text)[0]
    except Exception as exc:
        raise ProviderError(str(exc)) from exc
    code = {"zh-cn": "zh-CN", "zh-tw": "zh-TW"}.get(best.lang, best.lang)
    return code, round(best.prob, 3)


def _chunks(text, limit):
    """Split text into pieces of at most `limit` characters, preferring sentence boundaries."""
    import re
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?\u0964\u3002])\s+", text):
        while len(s) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.append(s[:limit])
            s = s[limit:]
        if cur and len(cur) + len(s) + 1 > limit:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


class Provider:
    name = "base"
    label = "Base"

    def configured(self):
        return True

    def translate_many(self, texts, source, target):
        """Return (translations, detected_source_or_None)."""
        raise NotImplementedError

    def detect(self, text):
        raise NotImplementedError


class GoogleCloudProvider(Provider):
    name, label = "google", "Google Cloud Translation API"
    URL = "https://translation.googleapis.com/language/translate/v2"

    def __init__(self, api_key=""):
        self.api_key = api_key

    def configured(self):
        return bool(self.api_key)

    def _check(self, resp):
        try:
            body = resp.json()
        except ValueError:
            raise ProviderError(f"invalid response (HTTP {resp.status_code})") from None
        if resp.status_code != 200 or "error" in body:
            msg = body.get("error", {}).get("message", f"HTTP {resp.status_code}")
            raise ProviderError(msg)
        return body["data"]

    def translate_many(self, texts, source, target):
        data = [("q", t) for t in texts] + [("target", target), ("format", "text")]
        if source != "auto":
            data.append(("source", source))
        resp = _request("post", self.URL, params={"key": self.api_key}, data=data)
        items = self._check(resp)["translations"]
        detected = items[0].get("detectedSourceLanguage")
        return [i["translatedText"] for i in items], detected

    def detect(self, text):
        resp = _request("post", self.URL + "/detect", params={"key": self.api_key}, data={"q": text})
        best = self._check(resp)["detections"][0][0]
        return best["language"], best.get("confidence")


class MicrosoftProvider(Provider):
    name, label = "microsoft", "Microsoft Translator API"
    URL = "https://api.cognitive.microsofttranslator.com"

    def __init__(self, key="", region="global"):
        self.key, self.region = key, region

    def configured(self):
        return bool(self.key)

    def _headers(self):
        return {"Ocp-Apim-Subscription-Key": self.key, "Ocp-Apim-Subscription-Region": self.region,
                "Content-Type": "application/json"}

    @staticmethod
    def _check(resp):
        try:
            body = resp.json()
        except ValueError:
            raise ProviderError(f"invalid response (HTTP {resp.status_code})") from None
        if resp.status_code != 200 or (isinstance(body, dict) and "error" in body):
            msg = body.get("error", {}).get("message", f"HTTP {resp.status_code}") if isinstance(body, dict) else f"HTTP {resp.status_code}"
            raise ProviderError(msg)
        return body

    def translate_many(self, texts, source, target):
        params = {"api-version": "3.0", "to": TO_MICROSOFT.get(target, target)}
        if source != "auto":
            params["from"] = TO_MICROSOFT.get(source, source)
        resp = _request("post", self.URL + "/translate", params=params, headers=self._headers(),
                        json=[{"Text": t} for t in texts])
        body = self._check(resp)
        detected = None
        if body and "detectedLanguage" in body[0]:
            code = body[0]["detectedLanguage"]["language"]
            detected = FROM_MICROSOFT.get(code, code)
        return [item["translations"][0]["text"] for item in body], detected

    def detect(self, text):
        resp = _request("post", self.URL + "/detect", params={"api-version": "3.0"}, headers=self._headers(),
                        json=[{"Text": text}])
        best = self._check(resp)[0]
        code = best["language"]
        return FROM_MICROSOFT.get(code, code), best.get("score")


class FreeProvider(Provider):
    """No API key needed. Uses the public Google Translate web endpoint through deep-translator."""
    name, label = "free", "Free (no key, deep-translator)"

    def translate_many(self, texts, source, target):
        try:
            from deep_translator import GoogleTranslator
            tr = GoogleTranslator(source=source, target=target)
            out = [tr.translate(t) or "" for t in texts]
        except Exception as exc:
            raise ProviderError(str(exc)) from exc
        return out, None

    def detect(self, text):
        return _langdetect(text)


class MyMemoryProvider(Provider):
    """MyMemory translation memory API: free, no key. ~5,000 characters/day anonymously, 50,000 if you
    pass an email address (MYMEMORY_EMAIL). Different service from Google, so it still works when the
    Google web endpoint has blocked you. Each request is limited to ~500 characters, so text is chunked."""
    name, label = "mymemory", "MyMemory (free, no key)"
    URL = "https://api.mymemory.translated.net/get"
    MAX_CHARS = 450
    CODE = {"no": "nb"}

    def __init__(self, email=""):
        self.email = email

    def _one(self, text, source, target):
        import html
        src = "Autodetect" if source == "auto" else self.CODE.get(source, source)
        params = {"q": text, "langpair": f"{src}|{self.CODE.get(target, target)}"}
        if self.email:
            params["de"] = self.email
        resp = _request("get", self.URL, params=params)
        try:
            body = resp.json()
        except ValueError:
            raise ProviderError(f"invalid response (HTTP {resp.status_code})") from None
        status = int(body.get("responseStatus") or resp.status_code)
        data = body.get("responseData") or {}
        translated = data.get("translatedText") or ""
        if status != 200:
            raise ProviderError(str(body.get("responseDetails") or f"HTTP {status}"))
        if translated.upper().startswith("MYMEMORY WARNING"):
            raise ProviderError("MyMemory daily free limit reached (set MYMEMORY_EMAIL to raise it)")
        return html.unescape(translated), data.get("detectedLanguage")

    def translate_many(self, texts, source, target):
        out, detected = [], None
        for t in texts:
            parts = []
            for piece in _chunks(t, self.MAX_CHARS):
                tr, det = self._one(piece, source, target)
                parts.append(tr)
                detected = detected or det
            out.append(" ".join(parts))
        return out, detected

    def detect(self, text):
        return _langdetect(text)
