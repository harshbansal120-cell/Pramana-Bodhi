"""Teacher voice personas, parent<->teacher messages, speaking-skills coaching and sign-in by voice.

No network: Gnani and the LLM are faked or absent, so these test the guarantees around them: phrases never carry
numbers into a lesson, nothing is sent without a spoken yes, a parent only reaches their own child's thread, and
speech scores move in the right direction for audio that really is flatter, noisier or more halting.
"""
import io
import json
import wave

import numpy as np
import pytest

from pramana import llm
from pramana.agent import brain, messages as MSG, onboard, tools, users
from pramana.db import DB
from pramana.speech import acoustics, assess as SA
from pramana.voice import gnani, persona as VP


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(VP, "VOICES_DIR", tmp_path / "voices")
    d = DB(tmp_path / "v.sqlite")
    users.ensure(d)
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s1','Ramam','beginner','hinglish',0)")
    d.x("INSERT INTO students(id, name, level, language, created_at) VALUES('s2','Asha','beginner','en',0)")
    return d


@pytest.fixture()
def no_llm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda role="generator": False)


def fake_llm(monkeypatch, plan: dict):
    full = brain._empty_plan(plan["action"])
    full.update(plan)
    monkeypatch.setattr(llm, "available", lambda role="generator": True)
    monkeypatch.setattr(llm, "ask", lambda role, system, user, schema, **kw: dict(full))


def tone(secs=3.0, rate=16000, f0=180.0, vibrato_st=0.0, noise=0.0, gaps=(), amp=0.3, seed=0):
    """A voiced, speech-like signal: harmonics on a (possibly gliding) pitch, with optional silent gaps and noise."""
    t = np.arange(int(secs * rate)) / rate
    st = vibrato_st * np.sin(2 * np.pi * 0.7 * t)                 # slow pitch movement, like intonation
    f = f0 * 2 ** (st / 12)
    phase = 2 * np.pi * np.cumsum(f) / rate
    x = sum(np.sin(k * phase) / k for k in range(1, 6)) * amp
    x *= 0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 3 * t))             # syllable-like envelope
    for a, b in gaps:
        x[int(a * rate):int(b * rate)] = 0
    x = np.concatenate([np.zeros(int(0.4 * rate)), x, np.zeros(int(0.4 * rate))])
    x = x + np.random.default_rng(seed).normal(0, noise + 1e-4, len(x))
    return x.astype(np.float32), rate


def wav(x, rate):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def make_teacher(db, name="Sunita", lang="hinglish"):
    return users.create(db, name, "teacher", lang)


# --------------------------------------------------------------------------- personas and phrases

def test_phrases_cannot_carry_numbers_or_symbols(db):
    t = make_teacher(db)
    p = VP.create(db, t["id"], "maths")
    assert VP.add_phrase(db, p["id"], "Shabaash mere sher", "praise")["lang"] == "hinglish"
    for bad in ("100 mein se 100!", "Answer is ५", "<excited> wow", ""):
        with pytest.raises(ValueError):
            VP.add_phrase(db, p["id"], bad, "praise")
    # ordinary Hindi words that look like number words are fine
    assert VP.add_phrase(db, p["id"], "Ek baar aur koshish karo", "encourage")["moment"] == "encourage"


def test_first_voice_for_a_subject_is_active_and_switching_is_exclusive(db):
    a, b = make_teacher(db, "Sunita"), make_teacher(db, "Ravi")
    pa = VP.create(db, a["id"], "maths")
    pb = VP.create(db, b["id"], "maths")
    assert VP.active_for(db, "maths")["id"] == pa["id"]
    VP.activate(db, pb["id"])
    assert VP.active_for(db, "maths")["id"] == pb["id"]
    assert VP.create(db, a["id"], "ganit")["id"] == pa["id"]          # subject aliases resolve to the same persona


def test_flavour_adds_phrase_around_reply_at_the_right_moment(db):
    phrases = [{"text": "Shabaash mere sher", "moment": "praise", "lang": "hinglish"},
               {"text": "Phir milenge", "moment": "goodbye", "lang": "hinglish"},
               {"text": "बहुत खूब", "moment": "praise", "lang": "hi"}]
    hits = [VP.flavour("Bilkul sahi! 3/4 hi jawab hai.", "praise", phrases, "hinglish", seed=str(i)) for i in range(40)]
    used = [u for _, u in hits if u]
    assert used and len(used) < 40                       # praise is frequent, not on every single answer
    for say, u in hits:
        assert "3/4" in say                              # the reply itself is never changed
        if u:
            assert say.startswith(u)
    say, u = VP.flavour("Aaj bahut accha kaam kiya.", "goodbye", phrases, "hinglish", seed="x")
    assert u == "Phir milenge" and say.endswith("Phir milenge.")
    # Devanagari phrases are kept out of English lessons
    en = [VP.flavour("Correct!", "praise", phrases, "en", seed=str(i))[1] for i in range(40)]
    assert "बहुत खूब" not in en


def test_lesson_replies_use_the_teachers_phrases_and_voice(db, no_llm):
    t = make_teacher(db)
    p = VP.create(db, t["id"], "maths")
    VP.add_phrase(db, p["id"], "Chalo bachchon, shuru karte hain", "greeting")
    r = brain.handle(db, "student", "s1", "mujhe percentage sikhao")
    assert r["say"].startswith("Chalo bachchon, shuru karte hain")
    assert r["voice"]["teacher"] == "Sunita" and r["persona_id"] == p["id"]
    assert r["voice"]["cloned"] is False and "Stand-in" in r["voice"]["label"]
    assert r["lanes"][0]["text"].startswith("Chalo bachchon")


def test_teacher_manages_voice_and_phrases_by_voice_without_llm(db, no_llm):
    t = make_teacher(db)
    r = brain.handle(db, "teacher", t["id"], "meri awaaz record karo")
    cap = r["data"]["capture"]
    assert cap["kind"] == "voice_take" and cap["line"] == 0 and "anumati" in cap["lines"][0]
    r = brain.handle(db, "teacher", t["id"], 'yeh phrase jodo taareef ke liye: "Shabaash mere sher"')
    assert r["understood"]["action"] == "add_phrase"
    assert [x["text"] for x in VP.find(db, t["id"], "maths")["phrases"]] == ["Shabaash mere sher"]
    assert VP.find(db, t["id"], "maths")["phrases"][0]["moment"] == "praise"
    r = brain.handle(db, "teacher", t["id"], "meri awaaz delete kar do")
    assert "Haan ya na" in r["say"] and VP.find(db, t["id"], "maths")
    r = brain.handle(db, "teacher", t["id"], "haan")
    assert r["understood"]["action"] == "confirm" and VP.find(db, t["id"], "maths") is None


def test_teacher_phrase_from_llm_plan(db, monkeypatch):
    t = make_teacher(db)
    fake_llm(monkeypatch, {"action": "add_phrase", "phrase": "Dimaag lagao beta", "moment": "hint", "reply_language": "hinglish"})
    r = brain.handle(db, "teacher", t["id"], "jab main hint deti hoon toh bolti hoon dimaag lagao beta, yeh yaad rakhna")
    assert "Dimaag lagao beta" in r["say"]
    assert VP.find(db, t["id"], "maths")["phrases"][0] == {**VP.find(db, t["id"], "maths")["phrases"][0], "moment": "hint"}


def test_recording_takes_quality_and_clone_with_fake_gnani(db, monkeypatch):
    t = make_teacher(db)
    p = VP.create(db, t["id"], "maths")
    noisy = VP.add_take(db, p["id"], 0, wav(*tone(4, noise=0.2)))
    assert not noisy["ok"] and noisy["quality"]["reason"] == "noisy"
    for i in range(4):
        assert VP.add_take(db, p["id"], i, wav(*tone(4, vibrato_st=2, seed=i)))["ok"]
    got = VP.get(db, p["id"])
    assert got["consent_at"] and "anumati" in got["consent_text"]
    sent = {}

    class R:
        status_code = 200

        def json(self):
            return {"success": True, "data": {"voice_clone_embedding": {"embedding": "abc", "shape": [1, 768], "dtype": "torch.bfloat16"}}}

    def post(url, **kw):
        sent["url"] = url
        sent["bytes"] = len(kw["files"]["audio_file"][1])
        return R()
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "k")
    monkeypatch.setattr(gnani.httpx, "post", post)
    out = VP.clone(db, p["id"])
    assert out["cloned_now"] and out["has_clone"] and sent["url"].endswith("/api/v1/tts/voice-clone/embeddings")
    secs = (sent["bytes"] - 44) / 2 / 16000
    assert 5 <= secs <= 30                                    # Gnani's accepted reference length
    vp = VP.voice_params(db, p["id"])
    assert vp["speaker_embedding"]["embedding"] == "abc"


def test_synthesize_with_clone_uses_vc_model_and_drops_tags(monkeypatch, tmp_path):
    monkeypatch.setattr(gnani.config, "GNANI_API_KEY", "k")
    monkeypatch.setattr(gnani.config, "CACHE", tmp_path)
    sent = {}

    class R:
        status_code = 200
        content = b"RIFF"
        headers = {"content-type": "audio/wav"}

    def post(url, **kw):
        sent.update(kw["json"])
        return R()
    monkeypatch.setattr(gnani.httpx, "post", post)
    gnani.synthesize("<excited> bahut badhiya", "hinglish", speaker_embedding={"embedding": "e", "shape": [1, 768], "dtype": "x"})
    assert sent["model"] == "vachana-vc-v1" and sent["text"] == "bahut badhiya" and "voice" not in sent
    gnani.synthesize("hello", "en", speed=0.93)
    assert sent["model"] == "timbre-v3.0" and sent["speed"] == 1.0          # snapped to an allowed Timbre speed


# --------------------------------------------------------------------------- parent <-> teacher

def test_parent_complaint_needs_a_spoken_yes_then_teacher_hears_and_replies(db, no_llm):
    t = make_teacher(db)
    par = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    other = users.create(db, "Kavita", "parent", "hinglish", ["s2"])
    r = brain.handle(db, "parent", par["id"], "teacher ko bata dijiye ki Ramam kal bimaar tha, homework nahi kar paaya")
    assert r["understood"]["action"] == "message_teacher" and "Bhej doon" in r["say"]
    assert MSG.for_teacher(db) == []                                     # nothing sent yet
    r = brain.handle(db, "parent", par["id"], "aur yeh bhi ki usse fractions mein dar lagta hai")
    assert "Poora message" in r["say"]
    r = brain.handle(db, "parent", par["id"], "haan bhej do")
    assert r["data"]["sent"]
    [m] = MSG.for_teacher(db)
    assert m["student"] == "Ramam" and "bimaar" in m["text"] and "fractions" in m["text"] and m["urgency"] == "urgent"

    g = brain.greet(db, "teacher", t["id"])
    assert "1 naye parent message" in g["say"]
    r = brain.handle(db, "teacher", t["id"], "koi message aaya hai kya?")
    assert r["understood"]["action"] == "read_messages" and "bimaar" in r["say"]
    r = brain.handle(db, "teacher", t["id"], "Ramam ke papa ko bolo ki koi baat nahi, kal practice kar lenge")
    assert r["understood"]["action"] == "message_parent" and "Bhej doon" in r["say"]
    brain.handle(db, "teacher", t["id"], "haan")
    assert MSG.get(db, m["id"])["status"] == "answered"

    assert "naya message" in brain.greet(db, "parent", par["id"])["say"]
    r = brain.handle(db, "parent", par["id"], "teacher ka jawab aaya kya?")
    assert r["understood"]["action"] == "check_replies" and "kal practice kar lenge" in r["say"]
    # privacy: the other parent sees nothing of this thread
    assert MSG.for_parent(db, other["id"]) == []
    assert "kal practice" not in brain.handle(db, "parent", other["id"], "teacher ka jawab aaya kya?")["say"]


def test_cancel_discards_the_message(db, no_llm):
    par = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    brain.handle(db, "parent", par["id"], "sir ko shikayat karni hai ki bus late aati hai")
    r = brain.handle(db, "parent", par["id"], "nahi rehne do")
    assert r["understood"]["action"] == "cancel" and MSG.for_teacher(db) == []


def test_llm_message_plan_keeps_the_parents_words(db, monkeypatch):
    par = users.create(db, "Meena", "parent", "en", ["s2"])
    fake_llm(monkeypatch, {"action": "message_teacher", "message": "Asha finds the homework too long", "message_kind": "feedback",
                           "urgency": "normal", "summary": "Homework length", "reply_language": "en"})
    brain.handle(db, "parent", par["id"], "please tell the teacher Asha finds the homework too long")
    fake_llm(monkeypatch, {"action": "confirm", "reply_language": "en"})
    brain.handle(db, "parent", par["id"], "yes go ahead")
    [m] = MSG.for_teacher(db)
    assert (m["text"], m["kind"], m["summary"]) == ("Asha finds the homework too long", "feedback", "Homework length")


# --------------------------------------------------------------------------- speaking skills

def test_phonetic_alignment_matches_devanagari_and_roman():
    al = SA.align("fraction ka matlab numerator denominator", "फ्रैक्शन का मतलब न्यूमरेटर")
    assert al["matched"] >= 4 and al["missed"] == ["denominator"]
    assert SA.align("seven simple sums", "seven simple sums")["matched"] == 3


def test_acoustics_tell_lively_from_monotone_and_halting_speech():
    flat = acoustics.features_from_samples(*tone(4, vibrato_st=0.0))
    lively = acoustics.features_from_samples(*tone(4, vibrato_st=4.0))
    assert lively["pitch_sd_st"] > flat["pitch_sd_st"] + 1.5
    assert abs(flat["pitch_median_hz"] - 180) < 15
    halting = acoustics.features_from_samples(*tone(5, gaps=((1.0, 2.3), (3.0, 4.2))))
    assert halting["long_pauses"] == 2
    noisy = acoustics.features_from_samples(*tone(4, noise=0.05))
    clean = acoustics.features_from_samples(*tone(4))
    assert clean["snr_db"] > noisy["snr_db"] + 10


def test_scores_move_the_right_way():
    task = SA.BY_ID["r1"]
    good = SA.score(task, task["text"], None, acoustics.features_from_samples(*tone(7, vibrato_st=3.5)), "en")["scores"]
    flat = SA.score(task, task["text"], None, acoustics.features_from_samples(*tone(7)), "en")["scores"]
    assert good["expressiveness"] > flat["expressiveness"] + 30
    half = SA.score(task, "the numerator tells us how many parts", None, None, "en")["scores"]
    assert good["pronunciation"] == 100 and half["pronunciation"] < 50
    umm = SA.score(SA.BY_ID["x3"], "umm I like umm cricket cricket because umm matlab it is fun", None,
                   {"speaking_span_secs": 6, "voiced_secs": 5, "long_pauses": 2}, "en")["scores"]
    smooth = SA.score(SA.BY_ID["x3"], "I like cricket because it is fun and I play it with my friends every evening", None,
                      {"speaking_span_secs": 6, "voiced_secs": 5, "long_pauses": 0}, "en")["scores"]
    assert smooth["fluency"] > umm["fluency"] + 25
    assert good["coherence"] is None                        # reading someone else's words shows no coherence


def test_coaching_models_the_missed_words(db):
    res = SA.score(SA.BY_ID["t3"], "numerator reciprocal percentage", None, None, "en")
    tip = SA.coach(res, "hinglish")
    assert tip["work_on"] == "pronunciation" and "denominator" in tip["model_words"] and "Suno" in tip["say"]


def test_speech_practice_by_voice_end_to_end(db, no_llm):
    r = brain.handle(db, "student", "s2", "can you check my pronunciation?")
    assert r["understood"]["action"] == "speech_practice" and r["navigate"] == {"view": "speaking"}
    task = r["data"]["speech"]["task"]
    assert task["focus"] == "pronunciation" and task["text"] in r["say"]
    feats = acoustics.features_from_samples(*tone(6, vibrato_st=3))
    # a number in a read sentence must not be taken as a lesson answer
    r = brain.handle(db, "student", "s2", task["text"], features=feats)
    assert r["understood"]["action"] == "speech_attempt"
    sc = r["data"]["speech"]["result"]["scores"]
    assert sc["pronunciation"] == 100 and sc["expressiveness"] is not None
    assert r["data"]["speech"]["profile"]["practice_attempts"] == 1
    r = brain.handle(db, "student", "s2", "stop")
    assert db.get_kv("speech:task:s2") is None
    # parents and teachers can now hear about it
    assert tools.child_snapshot(db, "s2")["speaking"]["practice_sessions"] == 1
    assert SA.class_summary(db)["students_with_speech_data"] == 1


def test_longer_lesson_speech_is_observed_quietly(db, no_llm):
    brain.handle(db, "student", "s1", "mujhe percentage sikhao")
    feats = acoustics.features_from_samples(*tone(4, vibrato_st=2))
    brain.handle(db, "student", "s1", "mujhe lagta hai pehle sau se divide karte hain phir multiply", features=feats)
    rows = db.q("SELECT kind FROM speech_attempts WHERE student_id='s1'")
    assert [r["kind"] for r in rows] == ["lesson"]


def test_speed_preference_by_voice(db, no_llm):
    par = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    r = brain.handle(db, "parent", par["id"], "thoda dheere boliye")
    assert r["understood"]["action"] == "slower" and r["speed"] == 0.8
    assert brain.greet(db, "parent", par["id"])["speed"] == 0.8


# --------------------------------------------------------------------------- sign in by voice

def test_voice_sign_in_new_teacher_then_existing(db, no_llm):
    r = onboard.identify(db, "Namaste, main Sunita hoon, teacher")
    assert r["state"]["confirm"]["role"] == "teacher" and "Haan ya na" in r["say"]
    r = onboard.identify(db, "haan", r["state"])
    assert r["done"]["role"] == "teacher" and r["done"]["user"]["name"] == "Sunita"
    r = onboard.identify(db, "main Sunita, teacher hoon")
    assert r["state"]["confirm"]["user_id"] == users.list_users(db, "teacher")[0]["id"]


def test_voice_sign_in_parent_links_child_and_asks_for_missing_parts(db, no_llm):
    r = onboard.identify(db, "main parent hoon")
    assert "naam" in r["say"].lower()
    r = onboard.identify(db, "mera naam Meena hai", r["state"])
    assert "bachche ka naam" in r["say"]
    r = onboard.identify(db, "Asha ki mummy", r["state"])
    assert "Asha ke parent" in r["say"]
    r = onboard.identify(db, "ji haan", r["state"])
    assert r["done"]["role"] == "parent" and [c["name"] for c in r["done"]["user"]["children"]] == ["Asha"]


def test_voice_sign_in_no_resets(db, no_llm):
    r = onboard.identify(db, "I am Ravi, a student")
    r = onboard.identify(db, "no", r["state"])
    assert r["done"] is None and not r["state"].get("confirm")


def test_rules_fallback_details_found_in_smoke_test(db, no_llm):
    p = brain._rules_plan("teacher", "Ramam ki mummy ko bolo ki chinta mat kijiye, hum practice karenge", {})
    assert (p["action"], p["student"], p["message"]) == ("message_parent", "Ramam", "chinta mat kijiye, hum practice karenge")
    assert brain._rules_plan("teacher", "mere phrases batao", {})["action"] == "list_phrases"
    assert brain._rules_plan("teacher", "yeh phrase jodo: Shabaash", {})["reply_language"] == "hinglish"
    par = users.create(db, "Meena", "parent", "hinglish", ["s1"])
    r = brain.handle(db, "parent", par["id"], "Ramam bolne mein kaisa hai?")
    assert "pronunciation" in r["say"] and "lesson" not in r["say"]
