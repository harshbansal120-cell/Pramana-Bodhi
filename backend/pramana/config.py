"""Paths and environment-driven settings."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA = Path(os.getenv("PRAMANA_DATA", ROOT / "data"))
RAW = DATA / "raw"          # downloaded / uploaded originals
RENDERS = DATA / "renders"  # slide and page images
CACHE = DATA / "cache"      # LLM response cache (keeps ingestion reproducible)
MODEL_CACHE = Path(os.getenv("PRAMANA_MODEL_CACHE", CACHE / "models"))   # downloaded embedding model (shareable across data folders)
LLM_TIMEOUT_S = float(os.getenv("PRAMANA_LLM_TIMEOUT", "60"))   # cap on one model call (Anthropic / Gemini SDKs)
AGENT_TIMEOUT_S = float(os.getenv("PRAMANA_AGENT_TIMEOUT", "15"))   # a spoken turn never waits longer; then the rules answer
DB_PATH = DATA / "pramana.sqlite"
MANIFEST = ROOT / "course.yaml"

for _d in (RAW, RENDERS, CACHE):
    _d.mkdir(parents=True, exist_ok=True)

GENERATOR = os.getenv("PRAMANA_GENERATOR", "anthropic:claude-opus-5-5")
VERIFIER = os.getenv("PRAMANA_VERIFIER", "anthropic:claude-sonnet-5-5")
BULK = os.getenv("PRAMANA_BULK", GENERATOR)
# Understands every spoken turn (intent, arguments, short replies). Latency matters more than depth here,
# so point it at a fast model when you can.
AGENT = os.getenv("PRAMANA_AGENT", BULK)

# Gnani voice stack: Prisma (speech-to-text) and Timbre (text-to-speech).
GNANI_API_KEY = os.getenv("GNANI_API_KEY", "")
GNANI_BASE = os.getenv("GNANI_BASE", "https://api.vachana.ai").rstrip("/")
GNANI_STT_MODEL = os.getenv("GNANI_STT_MODEL", "prisma-v3.0")
GNANI_TTS_MODEL = os.getenv("GNANI_TTS_MODEL", "timbre-v3.0")
GNANI_TTS_VOICE = os.getenv("GNANI_TTS_VOICE", "Shivani")
# Teacher voice clones are synthesised by Gnani's voice-clone model (embedding from a 5-30 s recording).
GNANI_VC_MODEL = os.getenv("GNANI_VC_MODEL", "vachana-vc-v1")
# Run a second STT pass with numbers as digits; disagreement between the passes flags a possibly misheard number.
GNANI_DUAL_PASS = os.getenv("GNANI_DUAL_PASS", "1") == "1"
# Timbre v3.0 inline audio tags (e.g. <excited>) on praise.
GNANI_TTS_TAGS = os.getenv("GNANI_TTS_TAGS", "1") == "1"
# Stream Gnani speech over WebSockets (Timbre TTS chunks, Prisma STT frames); REST stays as the fallback.
GNANI_STREAMING = os.getenv("GNANI_STREAMING", "1") == "1"

# Gemini Live: streaming speech in and out over one WebSocket from the browser (ephemeral token minted here).
GEMINI_LIVE_MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live")
GEMINI_LIVE_VOICE = os.getenv("GEMINI_LIVE_VOICE", "Kore")
GEMINI_LIVE_SILENCE_MS = int(os.getenv("GEMINI_LIVE_SILENCE_MS", "450"))   # end-of-turn silence; lower = snappier
# Which voice stack to use: "auto" (Gemini Live, then Gnani, then the browser), or force "live", "gnani", "browser".
VOICE_PROVIDER = os.getenv("PRAMANA_VOICE", "auto").lower()

EMBED_MODEL = os.getenv("PRAMANA_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
COVERAGE_THRESHOLD = float(os.getenv("PRAMANA_COVERAGE_THRESHOLD", "0.72"))

# Vision is the expensive ingestion stage; cap textbook pages sent to the model.
MAX_TEXTBOOK_FIGURE_PAGES = int(os.getenv("PRAMANA_MAX_FIGURE_PAGES", "60"))
