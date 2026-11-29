"""Speaking every Indian language from the first screen, understanding by meaning, and a brain that survives a bad model id.

No network: the LLM is absent or faked.
"""
import pytest

from pramana import llm
from pramana.agent import intents as INT, lang as LANG, onboard, users
from pramana.db import DB
from pramana.voice import translit


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "m.sqlite")
    users.ensure(d)
    return d


@pytest.fixture()
def no_llm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": False)


# ---- language detection

@pytest.mark.parametrize("text,code", [
    ("நான் ரவி, மாணவன்", "ta"), ("నేను రవి, విద్యార్థిని", "te"), ("আমি রবি, ছাত্র", "bn"), ("मी रवी आहे, विद्यार्थी", "mr"),
    ("मैं रवि हूँ, छात्र", "hi"), ("ನಾನು ರವಿ, ವಿದ್ಯಾರ್ಥಿ", "kn"), ("ഞാൻ രവി, വിദ്യാർത്ഥി", "ml"), ("હું રવિ છું", "gu"),
    ("ਮੈਂ ਰਵੀ ਹਾਂ", "pa"), ("ମୁଁ ରବି", "or"), ("Namaste, main Sunita hoon", "hinglish"), ("I am Ravi, a student", "en"),
])
def test_detects_every_language(text, code):
    assert LANG.detect(text) == code


def test_asked_language_switch():
    assert LANG.asked_language("Tamil mein baat karo") == "ta"
    assert LANG.asked_language("please speak in Telugu") == "te"


# ---- sign-in in any language, from the first greeting

def test_first_greeting_follows_screen_language(db, no_llm):
    r = onboard.identify(db, "", None, "ta")
    assert r["lang"] == "ta" and LANG.detect(r["say"]) == "ta" and r["tts_lang"] == "ta-IN"


@pytest.mark.parametrize("text,code", [("நான் ரவி, மாணவன்", "ta"), ("আমি রবি, ছাত্র", "bn"), ("నేను రవి, విద్యార్థిని", "te")])
def test_sign_in_replies_in_the_language_spoken(db, no_llm, text, code):
    r = onboard.identify(db, "", None, "en")
    r = onboard.identify(db, text, r["state"], "en")
    assert r["lang"] == code and LANG.detect(r["say"]) == code


def test_hinglish_sign_in_gets_devanagari_for_browser_voices(db, no_llm):
    r = onboard.identify(db, "Namaste, main Sunita hoon, teacher")
    assert r["lang"] == "hinglish" and r.get("speak_deva")
    assert LANG.detect(r["speak_deva"]) in ("hi", "mr")


def test_translit_keeps_english_words():
    out = translit.to_devanagari("Haan ya na boliye")
    assert LANG.detect(out) == "hi"
    assert "teacher" in translit.to_devanagari("Sunita, teacher?") or "टीचर" in translit.to_devanagari("Sunita, teacher?")


# ---- understanding by meaning when no AI model is available

@pytest.mark.parametrize("role,text,action", [
    ("student", "meri padhai kaisi chal rahi hai yaar", "progress"),
    ("student", "am I actually getting any better at this", "progress"),
    ("student", "aaj mujhe kya padhna chahiye", "study_today"),
    ("teacher", "kaun se bachche peeche reh gaye hain", "interventions_report"),
    ("teacher", "help me plan tomorrow's class on fractions", "lesson_plan"),
    ("parent", "ghar par main kaise madad karun", "home_activities"),
])
def test_intents_by_meaning(role, text, action):
    m = INT.match(role, text)
    assert m and m[0] == action


def test_intents_refuses_gibberish():
    assert INT.match("student", "qwzx plorb") is None


# ---- a rejected model id falls back to another configured model of the same provider

def test_llm_falls_back_when_model_id_rejected(monkeypatch):
    monkeypatch.setattr(llm.config, "AGENT", "google:gemini-nonexistent")
    monkeypatch.setattr(llm.config, "BULK", "google:gemini-good")
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    llm._OVERRIDE.pop("agent", None)

    class P:
        def __init__(self, ok): self.ok = ok

        def json(self, *a, **k):
            if not self.ok:
                raise llm.LLMError("Gemini API error: 404 models/gemini-nonexistent is not found")
            return {"ok": True}

    monkeypatch.setattr(llm, "_provider", lambda spec: P(spec.endswith("good")))
    try:
        assert llm.ask("agent", "s", "u", llm.obj(ok=llm.BOOL)) == {"ok": True}
        assert llm.spec_for("agent") == "google:gemini-good"
    finally:
        llm._OVERRIDE.pop("agent", None)
        llm.LAST_ERROR.pop("agent", None)


def test_brain_health_without_key(monkeypatch):
    from pramana.agent import routes

    monkeypatch.setattr(llm, "available", lambda role="generator": False)
    routes._HEALTH.clear()
    r = routes.brain_health(refresh=True)
    assert r["ai"] is False and "basic rules" in r["reason"]
    routes._HEALTH.clear()
