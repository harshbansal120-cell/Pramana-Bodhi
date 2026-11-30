"""Gnani voice stack: Prisma v3.0 (speech-to-text) and Timbre v3.0 (text-to-speech).

API reference: https://docs.gnani.ai (REST STT `POST {base}/stt/v3`, TTS `POST {base}/api/v1/tts/inference`,
auth header `X-API-Key-ID`). The key stays on the server; the browser only talks to `/api/voice/*`.

Noisy, code-mixed classroom speech is handled in layers:

* the browser sends one utterance at a time, cut by a voice-activity detector with an adaptive noise floor
  and the browser's own noise suppression and echo cancellation (frontend `voice/recorder.js`);
* Prisma is told what to expect: `keyterms` (maths words, concept names, student names), a `topic`, and
  `previous_text` (what Guru just asked, so "pachchees" after "What is 25% of 100?" is read as a number);
* language is a hint list (`hi-IN,en-IN`) or `indic-auto`, and `format=codemix` keeps Hinglish as spoken;
* a second pass with `format=transcribe` (numbers as digits) runs in parallel. Prisma returns no confidence
  scores, so disagreement between the two passes on a number is the signal that it may have been misheard,
  which feeds Guru's existing "did you say fifteen or fifty?" check rather than a diagnosis.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import logging

import httpx

from .. import config

log = logging.getLogger("pramana.voice")

# One keep-alive client for every Gnani call: reusing the TLS connection saves a handshake (often 100-300 ms) per request.
_client = httpx.Client(timeout=20.0, limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=120))


_RETRYABLE = (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError, httpx.ConnectError)


def _post(url: str, **kw) -> httpx.Response:
    """One Gnani request, retried once after a dropped connection or a 429. Seen live: Gnani sometimes resets the
    connection ("forcibly closed by the remote host") or rate-limits a burst; one quick retry keeps the spoken reply."""
    try:
        r = _client.post(url, **kw)
    except _RETRYABLE as e:
        log.warning("gnani: %s on %s; retrying once", type(e).__name__, url.rsplit("/", 2)[-2:])
        time.sleep(0.4)
        return _client.post(url, **kw)
    if r.status_code == 429:
        wait = min(2.0, float(r.headers.get("retry-after", "1") or 1))
        log.warning("gnani: 429 rate limited; retrying once after %.1fs", wait)
        time.sleep(wait)
        return _client.post(url, **kw)
    return r

TTS_LANG = {"en": "en-IN", "hinglish": "hi-en", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN",
            "kn": "kn-IN", "ml": "ml-IN", "gu": "gu-IN", "pa": "pa-IN"}       # Timbre v3.0 languages; anything else -> "auto"

# Words Prisma should expect in a maths lesson, in the scripts students actually use.
MATHS_KEYTERMS = [
    "fraction", "fractions", "numerator", "denominator", "percent", "percentage", "profit", "loss", "discount",
    "equation", "linear", "multiply", "divide", "division", "reciprocal", "equivalent", "simplify", "cost price",
    "selling price", "bata", "pratishat", "bhinn", "samikaran", "guna", "bhaag", "Guruji", "hint", "repeat",
    "भिन्न", "प्रतिशत", "समीकरण", "बटा", "अंश", "हर", "गुणा", "भाग", "फ्रैक्शन", "परसेंटेज", "डिवीजन",
]


class GnaniError(RuntimeError):
    pass


def upstream_error(service: str, status: int, body: str) -> str:
    """What the client is told about a provider failure: the status and a category. The provider's own response body is
    logged here, server-side, and never passed to the browser (it can echo request details)."""
    logging.getLogger("pramana.voice").warning("%s error %s: %s", service, status, (body or "")[:300])
    kind = ("the API key was rejected" if status in (401, 403) else "rate limit or quota reached" if status == 429 else
            "the request was not accepted" if 400 <= status < 500 else "the service had an error")
    return f"{service} error {status}: {kind}"


class GnaniUnavailable(GnaniError):
    """No API key configured."""


def available() -> bool:
    return bool(config.GNANI_API_KEY)


from ..keys import missing as _missing  # noqa: E402


def _headers() -> dict:
    if not available():
        raise GnaniUnavailable(_missing("Gnani speech (recognition, voices and voice cloning)", "GNANI_API_KEY"))
    return {"X-API-Key-ID": config.GNANI_API_KEY}


def _stt_once(audio: bytes, filename: str, content_type: str, fields: dict, timeout: float) -> dict:
    try:
        r = _post(f"{config.GNANI_BASE}/stt/v3", headers=_headers(), data=fields,
                       files={"audio_file": (filename, audio, content_type)}, timeout=timeout)
    except httpx.HTTPError as e:
        raise GnaniError(f"Could not reach Gnani STT: {e}") from e
    if r.status_code >= 400:
        raise GnaniError(upstream_error("Gnani STT", r.status_code, r.text))
    data = r.json()
    if data.get("success") is False:
        raise GnaniError(f"Gnani STT failed: {data}")
    return data


def transcribe(audio: bytes, *, filename: str = "utterance.wav", content_type: str = "audio/wav",
               languages: str = "hi-IN,en-IN", keyterms: list[str] | None = None, topic: str | None = None,
               previous_text: str | None = None, dual: bool | None = None, timeout: float = 20.0) -> dict:
    """One utterance (<= 30 s) -> {text, alternatives, language, latency_ms, provider}.

    `text` is the code-mixed transcript; `alternatives` holds the digits pass when it differs.
    """
    terms = list(dict.fromkeys([*(keyterms or []), *MATHS_KEYTERMS]))[:200]
    base = {"model": config.GNANI_STT_MODEL, "language_code": languages or "indic-auto",
            "keyterms": json.dumps(terms, ensure_ascii=False)}
    if topic:
        base["topic"] = topic[:1600]
    if previous_text:
        base["previous_text"] = previous_text[-600:]
    dual = config.GNANI_DUAL_PASS if dual is None else dual
    t0 = time.time()
    passes = {"codemix": {**base, "format": "codemix"}}
    if dual:
        passes["digits"] = {**base, "format": "transcribe"}
    out: dict[str, dict | Exception] = {}
    with ThreadPoolExecutor(max_workers=len(passes)) as pool:
        futs = {k: pool.submit(_stt_once, audio, filename, content_type, f, timeout) for k, f in passes.items()}
        for k, fut in futs.items():
            try:
                out[k] = fut.result()
            except Exception as e:          # one failed pass must not lose the other
                out[k] = e
    good = {k: v for k, v in out.items() if isinstance(v, dict)}
    if not good:
        err = next(iter(out.values()))
        raise err if isinstance(err, GnaniError) else GnaniError(str(err))
    primary = good.get("codemix") or good["digits"]
    text = (primary.get("transcript") or "").strip()
    alts = []
    other = good.get("digits") if primary is good.get("codemix") else None
    if other:
        alt = (other.get("transcript") or "").strip()
        if alt and alt != text:
            alts.append(alt)
    if not text and alts:
        text, alts = alts[0], []
    log.info("voice stt provider=gnani passes=%d ms=%d", len(passes), (time.time() - t0) * 1000)
    return {"text": text, "alternatives": alts, "language": primary.get("detected_language_code"),
            "latency_ms": round((time.time() - t0) * 1000), "provider": "gnani", "model": primary.get("model"),
            "truncated": bool(primary.get("truncated"))}


TIMBRE_SPEEDS = (0.8, 1.0, 1.2)     # Timbre v3.0 rejects any other speed with a 400


def synthesize(text: str, lang: str = "en", *, voice: str | None = None, speed: float = 1.0,
               container: str = "mp3", speaker_embedding: dict | None = None, timeout: float = 20.0) -> tuple[bytes, str]:
    """Spoken audio for already-verbalised text. Cached on disk: Guru repeats many phrases.

    With `speaker_embedding` (a teacher's voice clone) the request goes to Gnani's voice-clone model
    `vachana-vc-v1` on the same endpoint; its docs list no voice, speed or language fields for it, and inline
    audio tags are a Timbre v3.0 feature, so those are dropped for cloned speech.
    """
    if speaker_embedding:
        text = re.sub(r"<[a-z ]+>\s*", "", text).strip()
        body = {"text": text, "model": config.GNANI_VC_MODEL, "speaker_embedding": speaker_embedding,
                "audio_config": {"container": "wav", "encoding": "linear_pcm", "sample_rate": 24000}}
        container = "wav"
    else:
        voice = voice or config.GNANI_TTS_VOICE
        speed = min(TIMBRE_SPEEDS, key=lambda s: abs(s - float(speed or 1.0)))
        body = {"text": text, "model": config.GNANI_TTS_MODEL, "voice": voice, "language": TTS_LANG.get(lang, "auto"),
                "speed": speed, "audio_config": {"container": container, "sample_rate": 24000, "num_channels": 1}}
    mime = {"mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg"}.get(container, "application/octet-stream")
    key = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cache_dir = config.CACHE / "tts"
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{key}.{container}"
    if path.exists():
        log.info("voice tts provider=gnani cached=1 chars=%d", len(text))
        return path.read_bytes(), mime
    t0 = time.time()
    try:
        r = _post(f"{config.GNANI_BASE}/api/v1/tts/inference", headers={**_headers(), "Content-Type": "application/json"},
                       json=body, timeout=timeout)
    except httpx.HTTPError as e:
        raise GnaniError(f"Could not reach Gnani TTS: {e}") from e
    if r.status_code >= 400:
        raise GnaniError(upstream_error("Gnani TTS", r.status_code, r.text))
    path.write_bytes(r.content)
    log.info("voice tts provider=gnani cached=0 chars=%d ms=%d", len(text), (time.time() - t0) * 1000)
    return r.content, r.headers.get("content-type", mime)


def clone_embedding(reference_wav: bytes, timeout: float = 60.0) -> dict:
    """A teacher's recording (5-30 s of clean speech) -> Gnani voice-clone embedding {embedding, shape, dtype}.

    `POST {base}/api/v1/tts/voice-clone/embeddings` (multipart `audio_file`). Gnani returns the embedding
    itself rather than a voice id, so it is stored with the persona and sent with every synthesis request.
    """
    try:
        r = _post(f"{config.GNANI_BASE}/api/v1/tts/voice-clone/embeddings", headers=_headers(),
                       files={"audio_file": ("teacher_voice.wav", reference_wav, "audio/wav")}, timeout=timeout)
    except httpx.HTTPError as e:
        raise GnaniError(f"Could not reach Gnani voice cloning: {e}") from e
    if r.status_code >= 400:
        raise GnaniError(upstream_error("Gnani voice cloning", r.status_code, r.text))
    data = r.json()
    emb = ((data.get("data") or {}).get("voice_clone_embedding")) if isinstance(data, dict) else None
    if data.get("success") is False or not emb or not emb.get("embedding"):
        raise GnaniError(f"Gnani voice cloning returned no embedding: {str(data)[:200]}")
    return emb
