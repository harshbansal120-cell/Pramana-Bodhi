"""Import every backend module and build the FastAPI app, with no API keys and a throwaway data folder.

    python scripts/ci_import_check.py

Catches import-time errors (a missing dependency, a circular import, a bad route definition) that a syntax check
cannot. Used by .github/workflows/ci.yml; safe to run locally (never touches data/ or reads keys).
"""
import importlib
import os
import pkgutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["PRAMANA_DATA"] = tempfile.mkdtemp(prefix="pramana-import-check-")
os.environ.setdefault("PRAMANA_AUTH", "off")
for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GNANI_API_KEY"):
    os.environ[k] = ""
sys.path.insert(0, str(ROOT / "backend"))

import pramana  # noqa: E402

failed = []
names = [m.name for m in pkgutil.walk_packages(pramana.__path__, "pramana.")]
for name in names:
    try:
        importlib.import_module(name)
    except Exception as e:  # report every failure, not just the first
        failed.append(f"{name}: {type(e).__name__}: {e}")

from pramana.api import app  # noqa: E402

print(f"imported {len(names) - len(failed)}/{len(names)} modules; FastAPI app has {len(app.routes)} routes")
if failed:
    print("\n".join(failed))
    sys.exit(1)
