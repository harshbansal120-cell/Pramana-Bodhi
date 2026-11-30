"""AI and voice provider adapters, tested at the SDK / HTTP boundary with MOCKS (no network, no paid calls).

These verify request construction, response parsing and failure handling. They do NOT prove the live services work;
for that run the separately executable live smoke tests: `PRAMANA_LIVE_TESTS=1 pytest tests/live` (needs real keys).
"""
import json
from types import SimpleNamespace

import pytest

from pramana import config, llm
from pramana.voice import gnani, live

SCHEMA = llm.obj(answer=llm.STR, ok=llm.BOOL)


# ---- Gemini (google-genai) ---------------------------------------------------------------------------------------

def _google(responses):
    """A _Google adapter whose SDK client returns the given texts (or raises the given exceptions) in order."""
    p = object.__new__(llm._Google)
    from google.genai import types
    p.types, p.model, calls = types, "gemini-test", []

    def generate_content(**kw):
        calls.append(kw)
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(text=r)
    p.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return p, calls


def test_gemini_parses_json_and_sends_schema_and_system_prompt():
    p, calls = _google(['{"answer": "3/4", "ok": true}'])
    assert p.json("system rules", "user text", SCHEMA, [], 100) == {"answer": "3/4", "ok": True}
    kw = calls[0]
    assert kw["model"] == "gemini-test" and kw["config"].system_instruction == "system rules"
    assert kw["config"].response_mime_type == "application/json" and kw["config"].max_output_tokens == 100
    assert "JSON Schema" in kw["contents"][-1]


def test_gemini_retries_once_on_malformed_or_incomplete_json():
    p, _ = _google(["not json at all", '{"answer": "x", "ok": false}'])
    assert p.json("s", "u", SCHEMA, [], 50)["answer"] == "x"
    p, _ = _google(['{"answer": "x"}', '{"ok": true}'])                 # missing a required key, twice
    with pytest.raises(llm.LLMError, match="malformed"):
        p.json("s", "u", SCHEMA, [], 50)


@pytest.mark.parametrize("exc", [TimeoutError("read timed out"), ConnectionError("network unreachable"),
                                 RuntimeError("429 RESOURCE_EXHAUSTED quota")])
def test_gemini_sdk_failures_become_llm_errors(exc):
    p, _ = _google([exc])
    with pytest.raises(llm.LLMError):
        p.json("s", "u", SCHEMA, [], 50)


# ---- Anthropic -----------------------------------------------------------------------------------------------------

def _anthropic(resp):
    import anthropic
    p = object.__new__(llm._Anthropic)
    p._sdk, p.model, calls = anthropic, "claude-test", []

    def create(**kw):
        calls.append(kw)
        return resp
    p.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return p, calls


def test_anthropic_uses_structured_output_and_parses_it():
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text='{"answer": "50%", "ok": true}')])
    p, calls = _anthropic(resp)
    assert p.json("sys", "hello", SCHEMA, [], 200) == {"answer": "50%", "ok": True}
    kw = calls[0]
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert kw["system"] == "sys" and kw["max_tokens"] == 200 and kw["model"] == "claude-test"


@pytest.mark.parametrize("stop,match", [("refusal", "declined"), ("max_tokens", "ran out")])
def test_anthropic_refusal_and_truncation_are_errors_not_answers(stop, match):
    p, _ = _anthropic(SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text="{")]))
    with pytest.raises(llm.LLMError, match=match):
        p.json("s", "u", SCHEMA, [], 10)


def test_sdk_clients_are_built_with_a_timeout(monkeypatch):
    seen = {}
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: seen.setdefault("anthropic", kw))
    llm._Anthropic("m")
    assert seen["anthropic"]["timeout"] == config.LLM_TIMEOUT_S
    from google import genai
    monkeypatch.setattr(genai, "Client", lambda **kw: seen.setdefault("google", kw))
    llm._Google("m")
    assert seen["google"]["http_options"].timeout == int(config.LLM_TIMEOUT_S * 1000)


# ---- Gnani Evon (OpenAI-compatible chat) -------------------------------------------------------------------------

class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._payload, self.text, self.content = status, payload, text or json.dumps(payload or {}), b"RIFF"
        self.headers = {"content-type": "audio/wav"}

    def json(self):
        return self._payload


def _evon(monkeypatch, *responses):
    p = llm._Gnani("evon-v3.5")
    sent = []
    seq = list(responses)
    monkeypatch.setattr(p.httpx, "post", lambda url, **kw: (sent.append((url, kw)), seq.pop(0))[1])
    return p, sent


def test_evon_extracts_json_from_prose_and_sends_the_key_header(monkeypatch):
    monkeypatch.setattr(config, "GNANI_API_KEY", "k-123")
    msg = 'Sure! Here you go: {"answer": "120", "ok": true} hope this helps'
    p, sent = _evon(monkeypatch, _Resp(200, {"choices": [{"message": {"content": msg}}]}))
    p.key = "k-123"
    assert p.json("s", "u", SCHEMA, [], 64) == {"answer": "120", "ok": True}
    url, kw = sent[0]
    assert url.endswith("/v1/chat/completions") and kw["headers"]["X-API-Key-ID"] == "k-123"
    assert kw["json"]["model"] == "evon-v3.5" and kw["json"]["messages"][0]["role"] == "system" and kw["timeout"] == 30


def test_evon_rejected_key_is_unavailable_and_server_errors_do_not_leak_the_body(monkeypatch):
    p, _ = _evon(monkeypatch, _Resp(401, {}, "unauthorised"))
    with pytest.raises(llm.LLMUnavailable):
        p.json("s", "u", SCHEMA, [], 10)
    p, _ = _evon(monkeypatch, _Resp(500, {}, "internal trace: secret-token-xyz"))
    with pytest.raises(llm.LLMError) as e:
        p.json("s", "u", SCHEMA, [], 10)
    assert "secret-token-xyz" not in str(e.value) and "500" in str(e.value)
    p, _ = _evon(monkeypatch, _Resp(429, {}, "slow down"))
    with pytest.raises(llm.LLMError, match="rate limit"):
        p.json("s", "u", SCHEMA, [], 10)


def test_evon_malformed_output_twice_is_an_error(monkeypatch):
    bad = _Resp(200, {"choices": [{"message": {"content": "no json here"}}]})
    p, _ = _evon(monkeypatch, bad, bad)
    with pytest.raises(llm.LLMError, match="malformed"):
        p.json("s", "u", SCHEMA, [], 10)


# ---- the agent never trusts the model blindly -------------------------------------------------------------------

def test_an_unknown_or_malformed_model_plan_falls_back_to_rules(tmp_path, monkeypatch):
    from pramana.agent import brain, users
    from pramana.db import DB
    db = DB(tmp_path / "x.sqlite")
    users.ensure(db)
    db.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Aarav','beginner','en',0)")
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    for bad in ({"action": "delete_all_students"}, {"nonsense": True}, "not even a dict"):
        monkeypatch.setattr(llm, "ask", lambda *a, _b=bad, **k: _b)
        r = brain.handle(db, "student", "s1", "fractions sikhao")
        assert r["say"] and r["understood"]["source"] != "llm"
    monkeypatch.setattr(llm, "ask", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("timeout")))
    r = brain.handle(db, "student", "s1", "percentages sikhao")
    assert r["say"] and r["understood"]["source"] != "llm"


def test_a_model_cannot_invent_a_student_for_a_teacher_report(tmp_path, monkeypatch):
    from pramana.agent import brain, users
    from pramana.db import DB
    db = DB(tmp_path / "y.sqlite")
    users.ensure(db)
    t = users.create(db, "Sunita", "teacher", "en")
    plan = brain._empty_plan("student_report", student="Zorawar", say="Zorawar scored 95% and is the best in class.")
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: plan)
    r = brain.handle(db, "teacher", t["id"], "how is Zorawar doing")
    assert "95%" not in r["say"]                                    # the backend, not the model, knows who exists


# ---- Gnani Prisma (STT) and Timbre (TTS) -------------------------------------------------------------------------

def test_prisma_request_and_dual_pass_parsing(monkeypatch):
    monkeypatch.setattr(config, "GNANI_API_KEY", "k")
    sent = []

    def post(url, **kw):
        sent.append((url, kw))
        fmt = kw["data"]["format"]
        return _Resp(200, {"transcript": "teen bata chaar" if fmt == "codemix" else "3/4", "detected_language_code": "hi-IN"})
    monkeypatch.setattr(gnani, "_post", post)
    r = gnani.transcribe(b"RIFF....", languages="hi-IN,en-IN", dual=True, keyterms=["Aarav"])
    assert r["text"] == "teen bata chaar" and r["alternatives"] == ["3/4"] and r["language"] == "hi-IN"
    url, kw = sent[0]
    assert url.endswith("/stt/v3") and kw["headers"]["X-API-Key-ID"] == "k" and "Aarav" in kw["data"]["keyterms"]


def test_prisma_one_failed_pass_keeps_the_other_and_errors_are_redacted(monkeypatch):
    monkeypatch.setattr(config, "GNANI_API_KEY", "k")
    monkeypatch.setattr(gnani, "_post", lambda url, **kw: _Resp(200, {"transcript": "pachaas"}) if kw["data"]["format"] == "codemix"
                        else _Resp(500, {}, "stack trace with internals"))
    assert gnani.transcribe(b"RIFF", dual=True)["text"] == "pachaas"
    monkeypatch.setattr(gnani, "_post", lambda url, **kw: _Resp(403, {}, "key abc rejected"))
    with pytest.raises(gnani.GnaniError) as e:
        gnani.transcribe(b"RIFF", dual=False)
    assert "abc" not in str(e.value) and "rejected" in str(e.value)


def test_no_gnani_key_is_a_clear_unavailable_error(monkeypatch):
    monkeypatch.setattr(config, "GNANI_API_KEY", "")
    with pytest.raises(gnani.GnaniUnavailable):
        gnani.transcribe(b"RIFF", dual=False)


def test_timbre_request_and_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GNANI_API_KEY", "k")
    monkeypatch.setattr(config, "CACHE", tmp_path)
    calls = []
    monkeypatch.setattr(gnani, "_post", lambda url, **kw: (calls.append((url, kw)), _Resp(200, {}, ""))[1])
    audio, mime = gnani.synthesize("Ek sau bees", "hinglish")
    assert calls and calls[0][0].endswith("/api/v1/tts/inference") and mime.startswith("audio/")
    body = calls[0][1]["json"]
    assert "Ek sau bees" in json.dumps(body, ensure_ascii=False)
    gnani.synthesize("Ek sau bees", "hinglish")
    assert len(calls) == 1                                        # repeated phrases come from the disk cache


# ---- Gemini Live token -------------------------------------------------------------------------------------------

def test_live_token_locks_model_and_redacts_errors(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    sent = []

    def post(url, headers=None, json=None, timeout=None):
        sent.append((url, headers, json))
        return _Resp(200, {"name": "auth_tokens/abc"})
    monkeypatch.setattr(live.httpx, "post", post)
    tok = live.create_token("agent")
    url, headers, body = sent[0]
    assert headers["x-goog-api-key"] == "g-key" and body["uses"] == 1
    # the request shape verified against the live API (v1alpha auth_tokens, bidiGenerateContentSetup, every field locked)
    assert url.endswith("/v1alpha/auth_tokens") and "fieldMask" not in body
    assert body["bidiGenerateContentSetup"] == tok["setup"]["setup"] and tok["token"] == "auth_tokens/abc"
    assert ".v1alpha.GenerativeService.BidiGenerateContentConstrained" in tok["ws_url"]
    assert "g-key" not in json.dumps(tok)                         # the real key never reaches the browser
    monkeypatch.setattr(live.httpx, "post", lambda *a, **k: _Resp(500, {}, "internal: g-key leaked"))
    with pytest.raises(RuntimeError) as e:
        live.create_token("agent")
    assert "g-key" not in str(e.value)


def test_an_overloaded_model_is_answered_by_another_for_this_call_only(monkeypatch):
    # seen live: Gemini "503 UNAVAILABLE ... high demand" and "504 DEADLINE_EXCEEDED" on one model while another answered
    monkeypatch.setattr(config, "AGENT", "google:busy-model")
    monkeypatch.setattr(config, "BULK", "google:free-model")
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    llm._OVERRIDE.pop("agent", None)
    seen = []

    class P:
        def __init__(self, spec): self.spec = spec

        def json(self, *a, **k):
            seen.append((self.spec, k.get("timeout", a[5] if len(a) > 5 else None)))
            if "busy" in self.spec:
                raise llm.LLMError("Gemini API error: 503 UNAVAILABLE. This model is currently experiencing high demand.")
            return {"ok": True}
    monkeypatch.setattr(llm, "_provider", P)
    try:
        assert llm.ask("agent", "s", "u", llm.obj(ok=llm.BOOL), timeout=15) == {"ok": True}
        assert llm.spec_for("agent") == "google:busy-model"          # not remembered: it was only busy
        assert seen[0][1] == 15                                     # the voice turn's short timeout reaches the provider
    finally:
        llm._OVERRIDE.pop("agent", None)
        llm.LAST_ERROR.pop("agent", None)


def test_gnani_retries_once_after_a_dropped_connection_or_429(monkeypatch):
    # seen live: "[WinError 10054] connection forcibly closed by the remote host" and 429 bursts from Gnani
    import httpx
    monkeypatch.setattr(gnani.time, "sleep", lambda s: None)
    calls = []

    def flaky(url, **kw):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ReadError("connection reset")
        return _Resp(200, {"ok": True})
    monkeypatch.setattr(gnani._client, "post", flaky)
    assert gnani._post("https://x/stt/v3").status_code == 200 and len(calls) == 2
    calls.clear()
    seq = [_Resp(429, {}, "slow down"), _Resp(200, {"ok": True})]
    monkeypatch.setattr(gnani._client, "post", lambda url, **kw: (calls.append(url), seq.pop(0))[1])
    assert gnani._post("https://x/tts").status_code == 200 and len(calls) == 2
