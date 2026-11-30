"""Gemini Live: low-latency streaming voice, used in preference to Gnani when a Gemini key is configured.

The browser opens ONE WebSocket straight to Gemini Live (mic audio up, Guru's voice down, built-in voice-activity
detection and barge-in), authorised by a short-lived *ephemeral token* minted here, so the API key never leaves
the server.

Live is the voice, not the brain. What Guru says is still decided by Pramana's server (the lesson engine, the
sign-in flow, the agent brain), because that is where answers are checked. The session is set up so that:

    1. for every user utterance Live calls the tool `respond(utterance)` instead of answering by itself;
    2. the browser forwards the utterance to Pramana (`/api/agent/turn` or `/api/agent/identify`);
    3. the reply goes back as the tool result, and Live speaks it word for word.

Text that Guru wants to say unprompted (a greeting, the first sign-in question) is sent as a user message starting
with the marker SAY_MARKER, which the system instruction tells Live to read aloud verbatim.

Docs: https://ai.google.dev/gemini-api/docs/live-api/ephemeral-tokens and https://ai.google.dev/api/live
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time

import httpx

from .. import config

log = logging.getLogger("pramana.voice")

API_BASE = "https://generativelanguage.googleapis.com"
# Ephemeral tokens exist only in v1alpha (verified against the live API and the google-genai SDK's own live client):
# both the token request and the browser's WebSocket must use v1alpha and the *Constrained* method.
TOKEN_API = "v1alpha"
WS_URL = (f"wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.{TOKEN_API}."
          f"GenerativeService.BidiGenerateContentConstrained")
SAY_MARKER = "[[SAY]]"

SYSTEM = f"""You are the voice of Guru, the maths teacher of Pramana Bodhi, a school learning app used by students, teachers and parents \
in India. You are ONLY the voice: you never decide what to say yourself.

Rules, always:
1. Whenever the user says anything (a question, an answer, a number, "yes", a name, small talk, anything), in ANY \
language or dialect, call the function `respond` with `utterance` set to exactly what they said, in the language and \
script they used (Hindi in Devanagari, Hinglish in Roman script, Tamil in Tamil script, and so on). Keep numbers exactly as spoken. Do not speak before the \
function returns.
2. When `respond` returns, say its `say` text aloud exactly, word for word, in the same language. Do not add, \
remove, translate, summarise or comment. Do not add greetings or filler like "Sure" or "Okay". If `say` is \
empty, stay silent.
3. If a user message starts with {SAY_MARKER}, say the text after the marker aloud exactly and do nothing else. \
Do not call any function for it.
4. If you could not make out any words (noise, silence, coughing), stay silent and do not call the function.
Pronunciation: speak every reply in the language and script it is written in, with a native speaker's pronunciation \
and natural regional accent: Tamil as Tamil, Telugu as Telugu, Bengali as Bengali, Marathi as Marathi, Kannada, \
Malayalam, Gujarati, Punjabi, Odia likewise; Hindi in Devanagari or in Roman script ("bilkul sahi") is read as natural Hindi, \
never letter by letter; English words inside Indian-language sentences are said the Indian-English way. Numbers are \
read in the reply's language. Sound like a kind, lively human teacher, not a machine: natural rhythm, small pauses between sentences, a smile in the voice, gentle emphasis on the key word. Speak at a natural pace for a child, with an Indian accent in English and natural Hindi pronunciation for Hindi or Hinglish text (read Roman-script Hindi as Hindi)."""

RESPOND_TOOL = {
    "name": "respond",
    "description": "Send what the user just said to Pramana Bodhi and get back exactly what to say in reply.",
    "parameters": {
        "type": "OBJECT",
        "properties": {"utterance": {"type": "STRING", "description": "Exactly what the user said, in their own language and script."}},
        "required": ["utterance"],
    },
    "behavior": "BLOCKING",            # wait for Pramana's answer before speaking (async is the 3.8 Live default)
}


def available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def _key() -> str:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""


def provider() -> str:
    """The voice stack the browser should use right now."""
    from . import gnani

    # Gnani (Prisma + Timbre) is the primary voice stack; Gemini Live is the fallback (the browser decides to fall back
    # when Gnani fails at run time, see `fallback()`). PRAMANA_VOICE=live still makes Live primary on purpose.
    want = config.VOICE_PROVIDER
    if want == "browser":
        return "browser"
    if want == "live" and available():
        return "live"
    if gnani.available():
        return "gnani"
    return "live" if available() else "browser"


def fallback() -> str | None:
    """What the browser switches to if the primary stack fails mid-conversation."""
    from . import gnani

    p = provider()
    if p == "gnani":
        return "live" if available() else "browser"
    if p == "live":
        return "gnani" if gnani.available() else "browser"
    return None


def setup_message(purpose: str = "agent") -> dict:
    """The first WebSocket message the browser sends (also locked into the token where the API allows)."""
    # LOW start sensitivity: Guru's own voice leaking from a laptop speaker must not count as the user interrupting;
    # a real voice close to the microphone still does. HIGH end sensitivity keeps replies snappy.
    vad = {"startOfSpeechSensitivity": "START_SENSITIVITY_LOW", "endOfSpeechSensitivity": "END_SENSITIVITY_HIGH",
           "prefixPaddingMs": 500, "silenceDurationMs": config.GEMINI_LIVE_SILENCE_MS}
    return {"setup": {
        "model": f"models/{config.GEMINI_LIVE_MODEL}",
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": config.GEMINI_LIVE_VOICE}}}},
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "tools": [{"functionDeclarations": [RESPOND_TOOL]}],
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "realtimeInputConfig": {"automaticActivityDetection": vad, "activityHandling": "START_OF_ACTIVITY_INTERRUPTS"},
    }}


def create_token(purpose: str = "agent", timeout: float = 10.0) -> dict:
    """Mint a single-use ephemeral token: 1 minute to open the session, 30 minutes of conversation."""
    if not available():
        raise RuntimeError("Set GEMINI_API_KEY to use Gemini Live.")
    now = dt.datetime.now(tz=dt.timezone.utc)
    iso = lambda d: d.isoformat().replace("+00:00", "Z")          # noqa: E731
    setup = setup_message(purpose)["setup"]
    # The whole setup (model, voice, system instruction, the respond tool, VAD) is locked into the token: with no
    # fieldMask every field is locked, so a token holder cannot change the system prompt or use it for anything else.
    body = {"uses": 1, "expireTime": iso(now + dt.timedelta(minutes=30)),
            "newSessionExpireTime": iso(now + dt.timedelta(minutes=1)),
            "bidiGenerateContentSetup": setup}
    t0 = time.time()
    headers = {"x-goog-api-key": _key(), "Content-Type": "application/json"}
    url = f"{API_BASE}/{TOKEN_API}/auth_tokens"
    r = httpx.post(url, headers=headers, json=body, timeout=timeout)
    if r.status_code == 400:
        # If a setup field is not accepted in a token, lock the model only (the browser then sends the full setup)
        log.warning("live token: full setup rejected (%s); retrying with the model locked only", r.text[:200])
        body["bidiGenerateContentSetup"] = {"model": setup["model"]}
        body["fieldMask"] = "model"
        r = httpx.post(url, headers=headers, json=body, timeout=timeout)
    if r.status_code >= 400:
        from .gnani import upstream_error
        raise RuntimeError(upstream_error("Gemini Live token", r.status_code, r.text))
    name = r.json().get("name")
    if not name:
        raise RuntimeError("Gemini Live returned no token")
    log.info("voice live token model=%s ms=%d", config.GEMINI_LIVE_MODEL, (time.time() - t0) * 1000)
    return {"token": name, "ws_url": WS_URL, "model": config.GEMINI_LIVE_MODEL, "voice": config.GEMINI_LIVE_VOICE,
            "setup": setup_message(purpose), "say_marker": SAY_MARKER}
