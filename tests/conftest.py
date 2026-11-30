import os
import sys
import tempfile
from pathlib import Path

# Isolate every test run from the developer's data folder (data/pramana.sqlite, uploads, model cache). This must happen
# before any `pramana` import: config reads PRAMANA_DATA at import time, and routes modules open the DB when imported.
# An explicitly set PRAMANA_DATA (e.g. a CI cache for the embedding model) is respected.
if not os.environ.get("PRAMANA_DATA"):
    os.environ["PRAMANA_DATA"] = tempfile.mkdtemp(prefix="pramana-test-")
# The functional tests call routes without signing in; access rules are tested on their own in tests/test_auth.py,
# which switches enforcement back on. (A real deployment enforces by default: PRAMANA_AUTH unset = enforce.)
os.environ.setdefault("PRAMANA_AUTH", "off")
# Never let the normal suite use a developer's real keys from .env (config.py loads .env, but load_dotenv does not
# override variables that are already set): no paid calls, and results that do not depend on whose machine runs them.
# Live provider tests opt in with PRAMANA_LIVE_TESTS=1 (tests/live).
if os.environ.get("PRAMANA_LIVE_TESTS") != "1":
    for _k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GNANI_API_KEY"):
        os.environ[_k] = ""
# The embedding model (~130 MB) is downloaded once and shared by test runs, outside any data folder.
os.environ.setdefault("PRAMANA_MODEL_CACHE", str(Path(tempfile.gettempdir()) / "pramana-test-models"))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
