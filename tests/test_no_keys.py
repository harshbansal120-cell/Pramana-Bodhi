"""Running without any API key (the default in tests, see conftest.py): every feature that needs a key says
"No API key configured" and names the variable to set, and the app reports which keys are missing."""
import pytest
from fastapi.testclient import TestClient

from pramana import keys, llm
from pramana.agent import brain, users
from pramana.api import app
from pramana.db import DB


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def sid(client):
    return client.post("/api/students", json={"name": "Keyless Student", "level": "beginner", "language": "hinglish"}).json()["id"]


def test_status_lists_missing_keys_without_revealing_any(client):
    k = client.get("/api/status").json()["keys"]
    assert k["any"] is False and k["gnani"] is False and not any(k["llm_roles"].values())
    envs = " ".join(m["env"] for m in k["missing"])
    assert "GEMINI_API_KEY" in envs and "GNANI_API_KEY" in envs
    assert all(m["enables"] for m in k["missing"])


def test_gnani_and_live_say_no_key_configured(client):
    r = client.post("/api/voice/tts", json={"text": "namaste", "lang": "hinglish"})
    assert r.status_code == 503 and r.json()["detail"].startswith(keys.PREFIX) and "GNANI_API_KEY" in r.json()["detail"]
    r = client.post("/api/voice/live/token", json={"purpose": "agent"})
    assert r.status_code == 503 and r.json()["detail"].startswith(keys.PREFIX) and "GEMINI_API_KEY" in r.json()["detail"]


def test_model_features_name_both_keys(client, sid):
    r = client.post("/api/chat", json={"student_id": sid, "message": "What is conditional probability?"})
    assert r.status_code == 503
    msg = r.json()["detail"]
    assert msg.startswith(keys.PREFIX) and "GEMINI_API_KEY" in msg and "ANTHROPIC_API_KEY" in msg


def test_translation_says_why_it_is_not_translated(client, sid):
    r = client.post(f"/api/guru/students/{sid}/language", json={"display": "ta", "terms": "en"}).json()
    assert r["translation"]["translated"] is False and r["translation"]["reason"].startswith(keys.PREFIX)


def test_brain_health_explains_the_rules_fallback(client):
    assert client.get("/api/agent/brain-health").json()["reason"].startswith(keys.PREFIX)


@pytest.fixture()
def db(tmp_path):
    d = DB(tmp_path / "k.sqlite")
    users.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Ramam','beginner','hinglish',0)")
    return d


def test_a_guessed_voice_reply_says_a_key_is_needed(db):
    assert not llm.available("agent")
    out = brain.handle(db, "student", "s1", "kal mausam kaisa rahega aur mujhe kya pehenna chahiye")
    assert out.get("no_key") and out["say"].startswith(brain.NO_KEY_NOTE["hinglish"].strip()[:20])
    out = brain.handle(db, "student", "s1", "what is the capital of france")
    assert out.get("no_key")


def test_a_clearly_understood_request_has_no_note(db):
    for text in ("how am i doing", "Guruji, mujhe percentage samjhao"):
        out = brain.handle(db, "student", "s1", text)
        assert not out.get("no_key"), text
        assert not out["say"].startswith(brain.NO_KEY_NOTE["hinglish"][:20])
