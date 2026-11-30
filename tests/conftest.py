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
# The embedding model (~130 MB) is downloaded once and shared by test runs, outside any data folder.
os.environ.setdefault("PRAMANA_MODEL_CACHE", str(Path(tempfile.gettempdir()) / "pramana-test-models"))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
