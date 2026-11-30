"""Build the Demo Mode audio: every line of the demo's conversations, spoken once by Gnani Timbre, then bundled.

    python scripts/build_demo_data.py     # first: the dataset and the captured conversations
    python scripts/build_demo_audio.py    # then: frontend/public/demo/audio/*.mp3 + frontend/src/demo/audio.json

This is the ONLY step that calls a voice provider. It runs on a developer machine with GNANI_API_KEY in .env, once.
The demo itself never calls Gnani (or any AI or speech service): it plays these files. See docs/DEMO_AUDIO_ASSETS.md.

Each clip in audio.json records the exact text it speaks. The frontend tests compare that text with the conversation
in data.json, so audio that no longer matches the data (after a data rebuild) fails the tests instead of misleading.
Clips whose text and voice are unchanged are not synthesised again.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if (ROOT / ".env").exists() else []:
    k, _, v = line.partition("=")
    if k.strip() == "GNANI_API_KEY" and v.strip() and not os.environ.get("GNANI_API_KEY"):
        os.environ["GNANI_API_KEY"] = v.strip().strip('"')

from pramana.voice import gnani  # noqa: E402
from pramana.voice.verbalize import verbalize  # noqa: E402

DATA = ROOT / "frontend" / "src" / "demo" / "data.json"
MANIFEST = ROOT / "frontend" / "src" / "demo" / "audio.json"
OUT = ROOT / "frontend" / "public" / "demo" / "audio"

# who speaks: separate voices so a visitor hears who is talking (all names fictional)
VOICES = {"guru": "Shivani", "student": "Riyaa", "teacher": "Kalpana", "parent": "Vasudha", "narrator": "Prakash"}

# Short narration for the tour's start, each role's start and the finale. The tour popups show the same words.
NARRATION = {
    "n-intro": "Welcome to Pramana Bodhi. This is an interactive demo with a fictional school. Nothing here is real data, "
               "and nothing you do changes anything. Let's see how a student, a teacher and a parent use it, mostly by voice.",
    "n-student": "First, Asha, a class 8 student. She learns by talking to Guru, in Hinglish. Listen to how Guru notices her mistake.",
    "n-teacher": "Now her teacher, Sunita. She asks about her class by voice, and Pramana answers from the students' own work.",
    "n-parent": "Finally, Asha's mother, Meena. She hears about Asha's week in plain words, and can message the teacher by voice.",
    "n-finale": "That's the tour. Every screen you saw is the real app, running on demo data in your browser. You can restart, "
                "replay any part, or exit to sign in.",
}


def clips(data: dict) -> list[dict]:
    out = []
    for role, conv in data["conversations"].items():
        for i, t in enumerate(conv["turns"]):
            user_lang = "hinglish"                    # every scripted visitor line is Hinglish
            out.append({"id": f"{role[0]}-u{i}", "role": role, "who": role, "text": t["user"], "lang": user_lang})
            res = t["res"]
            out.append({"id": f"{role[0]}-a{i}", "role": role, "who": "guru", "text": res["say"], "spoken": res.get("speak") or res["say"],
                        "lang": res.get("lang") or "hinglish"})
    for cid, text in NARRATION.items():
        out.append({"id": cid, "role": "narration", "who": "narrator", "text": text, "lang": "en"})
    return out


def main():
    if not gnani.available():
        sys.exit("GNANI_API_KEY is not set (in .env or the environment). This one-off step needs it; the demo never does.")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    old = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    manifest, made, kept = {}, 0, 0
    for c in clips(data):
        voice = VOICES[c["who"]]
        spoken = c.get("spoken") or verbalize(c["text"], c["lang"])
        key = hashlib.sha256(f"{voice}|{c['lang']}|{spoken}".encode()).hexdigest()[:12]
        name = f"{c['id']}-{key}.mp3"
        path = OUT / name
        if not path.exists():
            audio, _ = gnani.synthesize(spoken, c["lang"], voice=voice, speed=1.0, container="mp3", timeout=60)
            path.write_bytes(audio)
            made += 1
        else:
            kept += 1
        manifest[c["id"]] = {"src": f"/demo/audio/{name}", "text": c["text"], "who": c["who"], "voice": voice, "lang": c["lang"]}
    for f in OUT.glob("*.mp3"):                       # files no clip uses any more
        if f.name not in {m["src"].rsplit("/", 1)[1] for m in manifest.values()}:
            f.unlink()
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.glob("*.mp3")) // 1024
    print(f"{len(manifest)} clips ({made} synthesised, {kept} unchanged), {size} KB in {OUT.relative_to(ROOT)}; "
          f"manifest {MANIFEST.relative_to(ROOT)}{' (was ' + str(len(old)) + ')' if old else ''}")


if __name__ == "__main__":
    main()
