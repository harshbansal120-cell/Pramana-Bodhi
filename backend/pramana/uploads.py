"""Safe handling of uploaded files: an extension allow-list and size-capped reads.

Uploaded originals are stored under data/raw and served from /files/raw, so a stored `.html` or `.svg` would run script
on the app's own origin, and an extension taken verbatim from the filename could contain path separators. Every upload
goes through `safe_suffix` (only known, inert types) and `read_limited` (never more than the cap is held in memory).
"""
from __future__ import annotations

import os
import re

from fastapi import HTTPException, UploadFile

MB = 1024 * 1024
DOCUMENTS = {"pdf"}
VIDEO = {"mp4", "mkv", "webm", "mov"}
AUDIO = {"wav", "webm", "ogg", "mp3", "m4a"}
IMAGES = {"png", "jpg", "jpeg", "webp"}
TEXT = {"txt", "csv"}
CONTENT = DOCUMENTS | VIDEO | AUDIO | IMAGES | TEXT | {"docx", "pptx", "xlsx"}

LIMITS = {   # bytes; overridable with PRAMANA_MAX_UPLOAD_MB (applies to documents and video)
    "document": int(float(os.getenv("PRAMANA_MAX_UPLOAD_MB", "100")) * MB),
    "video": int(float(os.getenv("PRAMANA_MAX_VIDEO_MB", "500")) * MB),
    "audio": 15 * MB,             # one spoken utterance or a recording line (Prisma takes <= 30 s)
    "image": 8 * MB,
}


def safe_suffix(filename: str | None, allowed: set[str], default: str | None = None) -> str:
    """The lower-case extension (without the dot) if it is on the allow-list, else HTTP 400."""
    name = os.path.basename((filename or "").replace("\\", "/"))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not re.fullmatch(r"[a-z0-9]{1,5}", ext or ""):
        ext = ""
    if ext in allowed:
        return ext
    if not ext and default:
        return default
    raise HTTPException(400, f"file type .{ext or '?'} is not accepted here; allowed: {', '.join(sorted(allowed))}")


async def read_limited(file: UploadFile, limit: int) -> bytes:
    """Read an upload, refusing (HTTP 413) as soon as it exceeds `limit` bytes."""
    chunks, size = [], 0
    while True:
        chunk = await file.read(1 * MB)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"file too large (limit {limit // MB} MB)")
        chunks.append(chunk)
    return b"".join(chunks)
