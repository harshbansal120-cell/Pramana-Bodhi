"""LIVE provider smoke tests: real network calls with real keys (they may cost a little).

Skipped unless PRAMANA_LIVE_TESTS=1 and the provider's key is set. Run them from a machine with a .env:

    PRAMANA_LIVE_TESTS=1 python -m pytest tests/live -q -rs

They check authentication, request construction, model selection and response parsing against the real services,
which the mocked tests in tests/test_providers.py cannot.
"""
import os

import pytest

from pramana import config, llm
from pramana.guru.spoken import read

LIVE = os.getenv("PRAMANA_LIVE_TESTS") == "1"
pytestmark = pytest.mark.skipif(not LIVE, reason="set PRAMANA_LIVE_TESTS=1 (and provider keys) to run live provider tests")

try:                                   # pick up keys from .env when present (never printed)
    from dotenv import load_dotenv
    load_dotenv(config.ROOT / ".env")
except Exception:
    pass


def _need(*names):
    if not any(os.getenv(n) for n in names) and not (names == ("GNANI_API_KEY",) and config.GNANI_API_KEY):
        pytest.skip(f"no {' / '.join(names)} configured")


SCHEMA = llm.obj(ok=llm.BOOL, value=llm.STR)


@pytest.mark.parametrize("role", ["agent", "generator", "verifier", "bulk"])
def test_llm_role_answers_with_valid_json(role):
    spec = llm.spec_for(role)
    _need({"google": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gnani": "GNANI_API_KEY"}[spec.partition(":")[0]])
    out = llm.ask(role, "Reply with JSON only.", 'Set ok to true and value to the digits of "one hundred and twenty".', SCHEMA,
                  max_tokens=60)
    assert out["ok"] is True and "120" in out["value"], (spec, out)


def test_gemini_live_token():
    _need("GEMINI_API_KEY", "GOOGLE_API_KEY")
    from pramana.voice import live
    tok = live.create_token("agent")
    assert tok["token"].startswith("auth_tokens/") and tok["model"] == config.GEMINI_LIVE_MODEL


def test_gnani_timbre_then_prisma_round_trip():
    _need("GNANI_API_KEY")
    from pramana.voice import gnani
    audio, mime = gnani.synthesize("एक सौ बीस", "hi", container="wav")   # WAV, as the browser recorder sends
    assert len(audio) > 2000 and mime.startswith("audio/")
    heard = gnani.transcribe(audio, filename="t.wav", content_type="audio/wav", languages="hi-IN", dual=True)
    candidates = [heard["text"], *heard["alternatives"]]
    assert any(read(c).answer == 120 for c in candidates), heard          # Hindi number survives TTS -> STT -> reader


def test_gnani_english_round_trip():
    _need("GNANI_API_KEY")
    from pramana.voice import gnani
    audio, _ = gnani.synthesize("Three by four plus one by eight", "en", container="wav")
    heard = gnani.transcribe(audio, filename="t.wav", content_type="audio/wav", languages="en-IN,hi-IN", dual=True)
    assert any(read(c).numbers for c in [heard["text"], *heard["alternatives"]]), heard
