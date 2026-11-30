"""Gemini Live voice: provider choice, ephemeral-token minting, and the faster rules-first sign-in. No network."""
import pytest

from pramana import config
from pramana.agent import onboard
from pramana.db import DB
from pramana.voice import gnani, live


class _Resp:
    def __init__(self, code, data):
        self.status_code, self._data, self.text = code, data, str(data)

    def json(self):
        return self._data


@pytest.fixture()
def keys(monkeypatch):
    def set_(gemini=False, gnani_key=False, provider="auto"):
        monkeypatch.setenv("GEMINI_API_KEY", "g-test") if gemini else monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        monkeypatch.setattr(config, "GNANI_API_KEY", "n-test" if gnani_key else "")
        monkeypatch.setattr(config, "VOICE_PROVIDER", provider)
    return set_


def test_provider_prefers_gnani_then_live_then_browser(keys):
    keys(gemini=True, gnani_key=True)
    assert live.provider() == "gnani" and live.fallback() == "live"     # Gnani primary, Gemini Live the fallback
    keys(gemini=True, gnani_key=False)
    assert live.provider() == "live" and live.fallback() == "browser"
    keys(gemini=False, gnani_key=True)
    assert live.provider() == "gnani" and live.fallback() == "browser"
    keys(gemini=False, gnani_key=False)
    assert live.provider() == "browser"
    keys(gemini=True, gnani_key=True, provider="live")
    assert live.provider() == "live" and live.fallback() == "gnani"     # Live can still be forced


def test_token_locks_model_and_tool(keys, monkeypatch):
    keys(gemini=True)
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, body=json)
        return _Resp(200, {"name": "auth_tokens/abc"})
    monkeypatch.setattr(live.httpx, "post", post)
    tok = live.create_token("signin")
    assert tok["token"] == "auth_tokens/abc" and tok["ws_url"].endswith("BidiGenerateContentConstrained")
    # shape verified against the live API on 2026-11-30: v1alpha auth_tokens, the whole setup locked (no fieldMask)
    assert sent["url"].endswith("/v1alpha/auth_tokens") and sent["headers"]["x-goog-api-key"] == "g-test"
    assert ".v1alpha.GenerativeService.BidiGenerateContentConstrained" in tok["ws_url"]
    body = sent["body"]
    assert body["uses"] == 1 and body["bidiGenerateContentSetup"]["model"] == f"models/{config.GEMINI_LIVE_MODEL}"
    assert body["bidiGenerateContentSetup"] == tok["setup"]["setup"] and "fieldMask" not in body
    setup = tok["setup"]["setup"]
    assert setup["tools"][0]["functionDeclarations"][0]["name"] == "respond"
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"] and "inputAudioTranscription" in setup


def test_token_retries_with_model_only_constraints(keys, monkeypatch):
    keys(gemini=True)
    calls = []

    def post(url, headers, json, timeout):
        calls.append(json)
        return _Resp(400, {"error": "bad config"}) if len(calls) == 1 else _Resp(200, {"name": "auth_tokens/xyz"})
    monkeypatch.setattr(live.httpx, "post", post)
    assert live.create_token()["token"] == "auth_tokens/xyz"
    # the fallback still locks the model (only the model): the browser then sends the full setup itself
    assert calls[1]["bidiGenerateContentSetup"] == {"model": f"models/{config.GEMINI_LIVE_MODEL}"} and calls[1]["fieldMask"] == "model"


def test_no_key_no_token(keys):
    keys(gemini=False)
    with pytest.raises(RuntimeError):
        live.create_token()


@pytest.fixture()
def db(tmp_path):
    return DB(tmp_path / "o.sqlite")


def test_sign_in_skips_the_model_when_rules_understand(db, monkeypatch):
    monkeypatch.setattr(onboard.llm, "available", lambda role="generator": True)

    def boom(*a, **k):
        raise AssertionError("the model should not be called")
    monkeypatch.setattr(onboard, "llm_parse", boom)
    r = onboard.identify(db, "Student.", None)
    assert "name" in r["say"].lower() or "naam" in r["say"].lower()
    r = onboard.identify(db, "Asha", r["state"])                  # the bare name after "What is your name?"
    assert "Asha" in r["say"]
    r = onboard.identify(db, "haan", r["state"])
    assert r["done"] and r["done"]["user"]["name"] == "Asha"


def test_sign_in_still_uses_the_model_for_unclear_speech(db, monkeypatch):
    monkeypatch.setattr(onboard.llm, "available", lambda role="generator": True)
    called = []

    def parse(text, known):
        called.append(text)
        return {"role": "teacher", "name": "Sunita", "child": None, "language": "hinglish", "answer": "neither"}
    monkeypatch.setattr(onboard, "llm_parse", parse)
    onboard.identify(db, "kal se class ko padhane wali hoon wahi jo ganit leti hain", None)
    assert called
