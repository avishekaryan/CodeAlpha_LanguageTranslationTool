import os, tempfile, pytest
import translator_core as core

def test_empty_rejected():
    with pytest.raises(ValueError): core.translate("   ", "en", "ne")

def test_too_long_rejected():
    with pytest.raises(ValueError): core.translate("a" * 5000, "en", "ne")

def test_same_language_returns_input():
    assert core.translate("hello", "en", "en") == "hello"

def test_history_roundtrip():
    p = os.path.join(tempfile.mkdtemp(), "h.json")
    core.add_history({"source": "en", "target": "ne", "text": "hi", "result": "x"}, p)
    core.add_history({"source": "en", "target": "fr", "text": "hi", "result": "salut"}, p)
    h = core.load_history(p)
    assert len(h) == 2 and h[0]["target"] == "fr"
    core.clear_history(p)
    assert core.load_history(p) == []
