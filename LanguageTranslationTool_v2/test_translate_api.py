import pytest
import translate_api as T
from providers import Provider, ProviderError


class Fake(Provider):
    def __init__(self, name, fail=None, ok=True):
        self.name, self.label, self.fail, self.ok, self.calls = name, name, fail, ok, 0
    def configured(self): return self.ok
    def translate_many(self, texts, s, t):
        self.calls += 1
        if self.fail: raise ProviderError(self.fail)
        return [f"{self.name}:{x}" for x in texts], None


@pytest.fixture(autouse=True)
def reset(): T._blocked.clear()


def test_uses_first_configured_engine_and_skips_unconfigured():
    a, b = Fake("google", ok=False), Fake("microsoft")
    assert T.translate_text("hi", "en", "ne", [a, b]) == ("microsoft:hi", "microsoft") and a.calls == 0


def test_falls_back_when_engine_fails():
    assert T.translate_text("hi", "auto", "ne", [Fake("google", fail="boom"), Fake("mymemory")])[1] == "mymemory"


def test_rate_limited_engine_is_cooled_down():
    a, b = Fake("free", fail="Server Error: too many requests"), Fake("mymemory")
    T.translate_text("one", "en", "fr", [a, b]); T.translate_text("two", "en", "fr", [a, b])
    assert a.calls == 1


def test_all_fail_message_and_validation():
    with pytest.raises(RuntimeError, match=".env"): T.translate_text("hi", "en", "fr", [Fake("x", fail="boom")])
    with pytest.raises(ValueError): T.translate_text("  ", "en", "fr", [Fake("x")])
    with pytest.raises(ValueError): T.translate_text("a" * 5000, "en", "fr", [Fake("x")])
    assert T.translate_text("hello", "en", "en", [Fake("x")]) == ("hello", "none")


def test_language_list_and_env_keys(monkeypatch):
    langs = T.get_languages()
    assert langs["nepali"] == "ne" and langs["english"] == "en" and len(langs) > 60
    monkeypatch.setenv("GOOGLE_API_KEY", "K")
    assert T.providers()[0].configured() and T.providers()[0].api_key == "K"
