"""Streaming Gnani speech, and voice latency measurement.

Timbre TTS over WebSocket (`wss://api.vachana.ai/api/v1/tts`) streams base64 PCM chunks as they are synthesised, so
the browser can start playing within a few hundred milliseconds instead of waiting for the whole file. Prisma STT over
WebSocket (`wss://api.vachana.ai/stt/v3/stream`) takes raw 16 kHz PCM in 1,024-byte frames while the student speaks
and returns a transcript per segment once Gnani's own VAD sees the end of speech: no upload after the student stops.

Both are proxied by this server so the key never reaches the browser. If a streaming call fails, the caller falls back
to the REST endpoints in `gnani.py`, which stay unchanged.

Latency: the browser reports end-of-speech -> first audible audio, first audio chunk, and interruption response;
`summary()` gives medians and 90th percentiles per provider against the product targets.
"""
from __future__ import annotations

import base64
import json
import logging
import time
from collections import deque

from .. import config
from . import gnani

log = logging.getLogger("pramana.voice")

TTS_WS = "wss://api.vachana.ai/api/v1/tts"
STT_WS = "wss://api.vachana.ai/stt/v3/stream"
STREAM_RATE = 24000

TARGETS_MS = {"first_audio": 800, "tts_first_chunk": 250, "interrupt": 300}
_metrics: deque = deque(maxlen=2000)


def _ws_base(url: str) -> str:
    return url.replace("https://", "wss://").replace("http://", "ws://")


def tts_stream(text: str, lang: str = "en", voice: str | None = None, speed: float = 1.0):
    """Yield raw 16-bit mono PCM at 24 kHz as Timbre produces it. Raises GnaniError before the first chunk on failure."""
    from websockets.sync.client import connect

    headers = {"X-API-Key-ID": config.GNANI_API_KEY}
    speed = min(gnani.TIMBRE_SPEEDS, key=lambda s: abs(s - float(speed or 1.0)))
    req = {"text": text, "model": config.GNANI_TTS_MODEL, "voice": voice or config.GNANI_TTS_VOICE,
           "language": gnani.TTS_LANG.get(lang, "auto"), "speed": speed,
           "audio_config": {"sample_rate": STREAM_RATE, "num_channels": 1, "sample_width": 2, "encoding": "linear_pcm",
                            "container": "raw"}}
    base = getattr(config, "GNANI_BASE", "https://api.vachana.ai")
    url = _ws_base(base) + "/api/v1/tts" if base else TTS_WS
    t0 = time.time()
    first = True
    try:
        ws = connect(url, additional_headers=headers, open_timeout=8, max_size=None)
    except Exception as e:
        raise gnani.GnaniError(f"Could not open Gnani streaming TTS: {e}") from e
    with ws:
        ws.send(json.dumps(req, ensure_ascii=False))
        while True:
            msg = ws.recv(timeout=20)
            if isinstance(msg, bytes):                  # tolerate a binary PCM variant
                if msg:
                    if first:
                        log.info("voice tts provider=gnani-stream first_chunk_ms=%d", (time.time() - t0) * 1000)
                        first = False
                    yield msg
                continue
            data = json.loads(msg)
            kind = data.get("type")
            if kind == "error":
                raise gnani.GnaniError(f"Gnani streaming TTS error: {data.get('message')}")
            if kind == "audio":
                chunk = base64.b64decode((data.get("data") or {}).get("audio") or "")
                if chunk:
                    if first:
                        log.info("voice tts provider=gnani-stream first_chunk_ms=%d", (time.time() - t0) * 1000)
                        first = False
                    yield chunk
            elif kind == "complete":
                tail = base64.b64decode((data.get("data") or {}).get("audio") or "")
                if tail:
                    yield tail
                log.info("voice tts provider=gnani-stream total_ms=%d chars=%d", (time.time() - t0) * 1000, len(text))
                return


def stt_headers(languages: str, keyterms: list[str], topic: str | None, previous_text: str | None, fmt: str = "codemix") -> dict:
    h = {"x-api-key-id": config.GNANI_API_KEY, "model": config.GNANI_STT_MODEL, "language_code": languages or "indic-auto",
         "format": fmt, "x-sample-rate": "16000"}
    terms = list(dict.fromkeys([*(keyterms or []), *gnani.MATHS_KEYTERMS]))[:200]
    h["keyterms"] = json.dumps(terms, ensure_ascii=True)            # headers must be ASCII
    if topic:
        h["topic"] = topic[:600]
    if previous_text and previous_text.isascii():
        h["previous_text"] = previous_text[-300:].replace("\n", " ")
    return h


# --------------------------------------------------------------------------- latency metrics

def record(provider: str, kind: str, ms: float) -> None:
    if kind in TARGETS_MS and 0 <= ms < 60000:
        _metrics.append({"provider": provider, "kind": kind, "ms": float(ms), "ts": time.time()})
        log.info("voice latency provider=%s kind=%s ms=%d", provider, kind, ms)


def summary() -> dict:
    out: dict[str, dict] = {}
    for m in _metrics:
        out.setdefault(m["provider"], {}).setdefault(m["kind"], []).append(m["ms"])
    res = {}
    for prov, kinds in out.items():
        res[prov] = {}
        for k, xs in kinds.items():
            xs = sorted(xs)
            p50 = xs[len(xs) // 2]
            p90 = xs[min(len(xs) - 1, int(0.9 * (len(xs) - 1) + 0.5))]
            res[prov][k] = {"n": len(xs), "p50_ms": round(p50), "p90_ms": round(p90), "target_ms": TARGETS_MS[k],
                            "meets_target": p50 <= TARGETS_MS[k]}
    return {"targets_ms": TARGETS_MS, "providers": res,
            "note": "Measured in your browser since the server started; targets are product goals, not provider guarantees."}
