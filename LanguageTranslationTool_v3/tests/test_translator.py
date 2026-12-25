import io
import pytest
import requests

import providers as P
import service as S
from app import create_app
from providers import GoogleCloudProvider, MicrosoftProvider, ProviderError, Provider


class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body
    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(P.time, "sleep", lambda s: None)


# ---------- official API request/response formats ----------
def test_google_request_and_parse(monkeypatch):
    seen = {}
    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        return FakeResp(200, {"data": {"translations": [
            {"translatedText": "Namaste", "detectedSourceLanguage": "en"},
            {"translatedText": "Dhanyabad"}]}})
    monkeypatch.setattr(requests, "post", fake_post)
    out, det = GoogleCloudProvider("KEY").translate_many(["Hello", "Thanks"], "auto", "ne")
    assert out == ["Namaste", "Dhanyabad"] and det == "en"
    assert seen["url"].endswith("/language/translate/v2") and seen["params"] == {"key": "KEY"}
    assert ("q", "Hello") in seen["data"] and ("target", "ne") in seen["data"]
    assert not any(k == "source" for k, _ in seen["data"])   # auto => no source sent


def test_google_error_message(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp(400, {"error": {"message": "API key not valid"}}))
    with pytest.raises(ProviderError, match="API key not valid"):
        GoogleCloudProvider("bad").translate_many(["x"], "en", "ne")


def test_microsoft_request_and_parse(monkeypatch):
    seen = {}
    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        return FakeResp(200, [{"detectedLanguage": {"language": "zh-Hans", "score": 1.0},
                               "translations": [{"text": "Hello", "to": "en"}]}])
    monkeypatch.setattr(requests, "post", fake_post)
    out, det = MicrosoftProvider("K", "eastus").translate_many(["你好"], "auto", "en")
    assert out == ["Hello"] and det == "zh-CN"                       # code mapped back to canonical
    assert seen["params"]["to"] == "en" and "from" not in seen["params"]
    assert seen["headers"]["Ocp-Apim-Subscription-Key"] == "K"
    assert seen["headers"]["Ocp-Apim-Subscription-Region"] == "eastus"
    assert seen["json"] == [{"Text": "你好"}]


def test_microsoft_maps_chinese_target(monkeypatch):
    seen = {}
    monkeypatch.setattr(requests, "post", lambda url, **kw: (seen.update(kw), FakeResp(200, [{"translations": [{"text": "x"}]}]))[1])
    MicrosoftProvider("K").translate_many(["hi"], "en", "zh-TW")
    assert seen["params"]["to"] == "zh-Hant"


def test_retry_then_success(monkeypatch):
    calls = []
    def flaky(url, **kw):
        calls.append(1)
        return FakeResp(503) if len(calls) < 3 else FakeResp(200, {"data": {"translations": [{"translatedText": "ok"}]}})
    monkeypatch.setattr(requests, "post", flaky)
    assert GoogleCloudProvider("K").translate_many(["a"], "en", "fr")[0] == ["ok"]
    assert len(calls) == 3


def test_network_error_becomes_provider_error(monkeypatch):
    def boom(*a, **k): raise requests.ConnectionError("offline")
    monkeypatch.setattr(requests, "post", boom)
    with pytest.raises(ProviderError, match="network error"):
        GoogleCloudProvider("K").translate_many(["a"], "en", "fr")


# ---------- service logic ----------
class Fake(Provider):
    def __init__(self, name, fail=False, ok=True):
        self.name, self.label, self.fail, self.ok, self.calls = name, name.title(), fail, ok, []
    def configured(self): return self.ok
    def translate_many(self, texts, source, target):
        self.calls.append(list(texts))
        if self.fail: raise ProviderError("boom")
        return [f"[{target}]{t}" for t in texts], "en"
    def detect(self, text):
        if self.fail: raise ProviderError("boom")
        return "fr", 0.9


def svc(*providers): return S.TranslationService(list(providers))


def test_fallback_to_next_provider():
    a, b = Fake("google", fail=True), Fake("free")
    r = svc(a, b).translate("Hello", "en", "ne")
    assert r["provider"] == "free" and r["translation"] == "[ne]Hello"


def test_unconfigured_provider_is_skipped_and_all_fail_raises():
    s = svc(Fake("google", ok=False), Fake("free", fail=True))
    with pytest.raises(S.AllProvidersFailed): s.translate("Hello", "en", "ne")


def test_preferred_provider_first():
    a, b = Fake("google"), Fake("microsoft")
    assert svc(a, b).translate("Hi", "en", "fr", provider="microsoft")["provider"] == "microsoft"


def test_cache_avoids_second_api_call():
    a = Fake("google"); s = svc(a)
    s.translate("Hello", "en", "fr")
    r = s.translate("Hello", "en", "fr")
    assert r["cached"] is True and len(a.calls) == 1


def test_same_language_skips_api():
    a = Fake("google")
    assert svc(a).translate("Hello", "en", "en")["translation"] == "Hello" and not a.calls


@pytest.mark.parametrize("text,src,tgt", [("", "en", "fr"), ("   ", "en", "fr"), ("x", "xx", "fr"), ("x", "en", "auto"), ("a" * 20001, "en", "fr")])
def test_validation(text, src, tgt):
    with pytest.raises(S.ValidationError): svc(Fake("google")).translate(text, src, tgt)


def test_long_text_is_chunked_and_structure_preserved():
    text = "\n\n".join(f"Paragraph {i}. " + "Sentence here. " * 20 for i in range(30))
    a = Fake("google"); out = svc(a).translate(text, "en", "fr")["translation"]
    assert len(a.calls) > 1                                  # multiple batches
    assert all(len(t) <= S.SEGMENT_LIMIT for call in a.calls for t in call)
    assert out.count("\n\n") == text.count("\n\n")            # paragraph breaks survive
    assert "[fr]Paragraph 29." in out


def test_split_text_hard_cut_without_punctuation():
    pieces = S.split_text("x" * 5000, 2000)
    assert [len(p) for p, _ in pieces] == [2000, 2000, 1000]


def test_batches_respect_limits():
    segs = [(i, "a" * 1000) for i in range(10)]
    batches = S.make_batches(segs)
    assert all(sum(len(t) for _, t in b) <= S.BATCH_CHARS for b in batches) and sum(map(len, batches)) == 10


def test_rate_limiter():
    now = [0]
    lim = S.SlidingWindowLimiter(2, 60, clock=lambda: now[0])
    assert lim.allow("ip") and lim.allow("ip") and not lim.allow("ip")
    now[0] = 61
    assert lim.allow("ip")


def test_detect_fallback():
    assert svc(Fake("google", fail=True), Fake("free")).detect("bonjour")["language"] == "fr"


# ---------- HTTP API ----------
@pytest.fixture
def client():
    return create_app(service=svc(Fake("free")), rate_limit=1000).test_client()


def test_api_translate_ok(client):
    r = client.post("/api/translate", json={"text": "Hello", "source": "en", "target": "ne"})
    assert r.status_code == 200 and r.json["translation"] == "[ne]Hello" and r.json["chars"] == 5


def test_api_validation_errors(client):
    assert client.post("/api/translate", json={"text": "", "target": "ne"}).status_code == 400
    assert client.post("/api/translate", json={"text": "hi", "target": "zz"}).status_code == 400
    assert client.post("/api/translate", data="not json").status_code == 400


def test_api_502_when_all_fail():
    c = create_app(service=svc(Fake("free", fail=True)), rate_limit=1000).test_client()
    r = c.post("/api/translate", json={"text": "hi", "target": "fr"})
    assert r.status_code == 502 and "unavailable" in r.json["error"]


def test_api_rate_limit():
    c = create_app(service=svc(Fake("free")), rate_limit=2).test_client()
    codes = [c.post("/api/translate", json={"text": "hi", "target": "fr"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_api_languages_health_detect(client):
    langs = client.get("/api/languages").json
    assert any(l["code"] == "ne" and l["name"] == "Nepali" for l in langs)
    assert client.get("/api/health").json["providers"][0]["configured"] is True
    assert client.post("/api/detect", json={"text": "bonjour"}).json["language"] == "fr"


def test_api_history_roundtrip(client):
    client.post("/api/translate", json={"text": "Hello", "source": "en", "target": "fr"})
    h = client.get("/api/history").json
    assert h[0]["text"] == "Hello" and h[0]["result"] == "[fr]Hello"
    client.delete("/api/history")
    assert client.get("/api/history").json == []


def test_api_file_upload(client):
    ok = client.post("/api/translate-file", data={"file": (io.BytesIO("Hello\nWorld".encode()), "a.txt"), "target": "fr", "source": "en"},
                     content_type="multipart/form-data")
    assert ok.status_code == 200 and ok.json["translation"] == "[fr]Hello\n[fr]World"
    bad = client.post("/api/translate-file", data={"file": (io.BytesIO(b"x"), "a.pdf"), "target": "fr"}, content_type="multipart/form-data")
    assert bad.status_code == 400


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and b"Language Translator" in r.data


# ---------- MyMemory provider + rate-limit handling ----------
from providers import MyMemoryProvider, _chunks


def test_mymemory_request_and_parse(monkeypatch):
    seen = {}
    def fake_get(url, **kw):
        seen.update(url=url, **kw)
        return FakeResp(200, {"responseStatus": 200, "responseData": {"translatedText": "Namaste &amp; swagat", "detectedLanguage": "en"}})
    monkeypatch.setattr(requests, "get", fake_get)
    out, det = MyMemoryProvider("me@x.com").translate_many(["Hello & welcome"], "auto", "ne")
    assert out == ["Namaste & swagat"] and det == "en"                       # HTML entities decoded
    assert seen["params"]["langpair"] == "Autodetect|ne" and seen["params"]["de"] == "me@x.com"


def test_mymemory_limit_warning_is_an_error(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResp(200, {"responseStatus": 200, "responseData": {
        "translatedText": "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY."}}))
    with pytest.raises(ProviderError, match="limit reached"):
        MyMemoryProvider().translate_many(["hi"], "en", "fr")


def test_mymemory_chunks_long_text(monkeypatch):
    calls = []
    def fake_get(url, **kw):
        calls.append(kw["params"]["q"])
        return FakeResp(200, {"responseStatus": 200, "responseData": {"translatedText": "X"}})
    monkeypatch.setattr(requests, "get", fake_get)
    out, _ = MyMemoryProvider().translate_many(["A sentence here. " * 80], "en", "fr")   # ~1300 chars
    assert len(calls) >= 3 and all(len(q) <= 450 for q in calls) and out[0].count("X") == len(calls)


def test_chunks_helper():
    assert [len(c) for c in _chunks("x" * 1000, 450)] == [450, 450, 100]


def test_rate_limited_engine_is_skipped_then_retried_later():
    now = [0.0]
    a, b = Fake("google", fail=True), Fake("free")
    a.fail_msg = "Server Error: You made too many requests"
    def boom(texts, s, t):
        a.calls.append(list(texts)); raise ProviderError(a.fail_msg)
    a.translate_many = boom
    s = S.TranslationService([a, b], clock=lambda: now[0], cooldown=120)
    s.translate("one", "en", "fr", use_cache=False)          # a fails with a rate-limit message -> cooled down
    assert len(a.calls) == 1
    s.translate("two", "en", "fr", use_cache=False)          # a is skipped (b answered first)
    assert len(a.calls) == 1
    now[0] = 500
    s.translate("three", "en", "fr", use_cache=False)        # cooldown over, a is tried again first
    assert len(a.calls) == 2


def test_final_error_message_is_helpful():
    with pytest.raises(S.AllProvidersFailed, match="add an API key"):
        svc(Fake("free", fail=True)).translate("hi", "en", "fr")


def test_free_engines_chain_google_web_then_mymemory(monkeypatch):
    class Blocked(Fake):
        def translate_many(self, texts, source, target):
            raise ProviderError("Server Error: You made too many requests to the server")
    mm = Fake("mymemory")
    r = svc(Blocked("free"), mm).translate("hello", "auto", "ne")
    assert r["provider"] == "mymemory" and r["translation"] == "[ne]hello"
