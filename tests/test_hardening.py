"""Regression tests for the engineering audit (docs/ENGINEERING_AUDIT.md): security hardening and data safety.

Every test runs against an isolated data folder (tests/conftest.py) and never touches data/pramana.sqlite.
"""
import io
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pramana import config
from pramana.guru.spoken import read

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client():
    from pramana.api import app
    return TestClient(app)


# ---- test isolation (audit H6)

def test_tests_never_use_the_developer_database():
    assert Path(config.DB_PATH).resolve() != (ROOT / "data" / "pramana.sqlite").resolve()
    assert not str(Path(config.DATA).resolve()).startswith(str((ROOT / "data").resolve()))


# ---- C1: the frontend route must never serve files outside the build folder

@pytest.mark.parametrize("path", ["/..%2F..%2Fcourse.yaml", "/%2E%2E/%2E%2E/course.yaml", "/..%5C..%5Ccourse.yaml",
                                  "/C:%5CWindows%5Cwin.ini", "//etc/passwd", "/..%2F..%2Fdata%2Fpramana.sqlite",
                                  "/%2Fproc%2Fself%2Fenviron"])
def test_spa_route_does_not_serve_files_outside_the_build(client, path):
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.skip("frontend not built")
    r = client.get(path)
    assert r.status_code == 200 and "<!doctype html>" in r.text.lower()          # always the app shell
    assert "Default corpus" not in r.text and "[fonts]" not in r.text and "root:" not in r.text


def test_spa_route_still_serves_built_files_and_unknown_api_is_404(client):
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.skip("frontend not built")
    assert "<!doctype html>" in client.get("/").text.lower()
    assert "<!doctype html>" in client.get("/parent/overview").text.lower()     # client-side page
    assert client.get("/api/does-not-exist").status_code == 404
    assert client.get("/api/status").headers.get("x-content-type-options") == "nosniff"


# ---- H1/H2: uploads

def _class(client):
    return client.post("/api/school/classes", json={"grade": "8", "subject": "maths", "section": "A"}).json()


@pytest.mark.parametrize("name", ["evil.html", "x.svg", "a./../../x", "script.js", "noext"])
def test_content_upload_rejects_active_or_unsafe_file_types(client, name):
    c = _class(client)
    r = client.post(f"/api/school/classes/{c['id']}/content", data={"kind": "notes", "title": "t"},
                    files={"file": (name, io.BytesIO(b"<script>alert(1)</script>"), "application/octet-stream")})
    assert r.status_code == 400, r.text
    assert not list(Path(config.RAW).glob("school-*html")) and not list(Path(config.RAW).glob("school-*svg"))


def test_content_upload_accepts_allowed_types(client):
    c = _class(client)
    r = client.post(f"/api/school/classes/{c['id']}/content", data={"kind": "notes", "title": "notes"},
                    files={"file": ("notes.txt", io.BytesIO(b"fractions are parts of a whole"), "text/plain")})
    assert r.status_code == 200, r.text


def test_ingest_upload_requires_pdf_and_is_size_capped(client, monkeypatch):
    r = client.post("/api/ingest/upload", data={"kind": "textbook", "title": "x"},
                    files={"file": ("book.html", io.BytesIO(b"<html>"), "text/html")})
    assert r.status_code == 400
    from pramana import uploads
    monkeypatch.setitem(uploads.LIMITS, "document", 10)
    r = client.post("/api/ingest/upload", data={"kind": "textbook", "title": "x"},
                    files={"file": ("book.pdf", io.BytesIO(b"%PDF-" + b"0" * 50), "application/pdf")})
    assert r.status_code == 413


def test_safe_suffix_and_read_limited_units():
    import asyncio

    from fastapi import HTTPException
    from starlette.datastructures import UploadFile

    from pramana.uploads import read_limited, safe_suffix

    assert safe_suffix("Notes.PDF", {"pdf"}) == "pdf"
    for bad in ("a.html", "a./../x", "..\\..\\x.exe"):
        with pytest.raises(HTTPException):
            safe_suffix(bad, {"pdf", "txt"})
    up = UploadFile(io.BytesIO(b"x" * 3000), filename="a.wav")
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_limited(up, 2000))
    assert e.value.status_code == 413


# ---- C3: spoken numbers in Devanagari (known issue #6)

@pytest.mark.parametrize("text,value", [
    ("एक सौ बीस", 120), ("पंद्रह", 15), ("पचास", 50), ("उनसठ", 59), ("निन्यानवे", 99), ("साढ़े तीन सौ", 350), ("डेढ़ सौ", 150),
    ("दो हज़ार पाँच सौ", 2500), ("तीन बटा चार", Fraction(3, 4)), ("तीन चौथाई", Fraction(3, 4)), ("teen chauthai", Fraction(3, 4)),
    ("saadhe teen sau", 350), ("paune do hazaar", 1750), ("sawa do sau", 225), ("मेरा जवाब एक सौ बीस है", 120), ("ek sau bees", 120),
])
def test_spoken_numbers_including_devanagari(text, value):
    assert read(text).answer == value


def test_fractions_are_not_reversed_and_percent_is_marked():
    assert read("तीन बटा चार").answer == Fraction(3, 4) != Fraction(4, 3)
    r = read("पच्चीस प्रतिशत")
    assert r.answer == 25 and r.numbers[0].is_percent


def test_fifteen_fifty_stay_flagged_as_confusable():
    from pramana.guru.spoken import confusable
    assert Fraction(50) in confusable(read("पंद्रह").answer)


# ---- found with live Gnani Prisma: transcripts end with a full stop --------------------------------------------------

@pytest.mark.parametrize("heard,value", [
    ("The answer is 25.", 25), ("25.", 25), ("3/4.", Fraction(3, 4)), ("x = 7.", 7), ("It is 2.5.", Fraction(5, 2)),
    ("0.75.", Fraction(3, 4)), ("एक सौ बीस।", 120), ("साढ़े तीन सौ।", 350), ("3 by 4 plus 1 by 8.", Fraction(1, 8)),
])
def test_punctuated_transcripts_are_read_correctly(heard, value):
    # exact shapes Gnani returned in the live test ("एक सौ बीस।" / "120", "3 by 4 plus 1 by 8."); "3/4." used to read as 3
    assert read(heard).answer == value
