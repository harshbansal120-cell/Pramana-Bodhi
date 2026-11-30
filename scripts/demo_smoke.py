"""Demo Mode smoke test: the whole guided tour in headless Chrome, with NO backend and NO keys.

    cd frontend && npm run build && cd ..
    python scripts/demo_smoke.py                 # 360, 768 and 1366 px wide; sound off except at 1366
    python scripts/demo_smoke.py --quick         # one width, sound off

Only the built files are served (a plain static server: there is no /api at all). The test fails if
  - any request goes to /api (the demo must answer everything in the browser),
  - any request goes to another site, except the web fonts (Google Fonts),
  - the page logs an error or throws, a step's popup is missing, a step never finishes, or the page scrolls sideways,
  - the demo router could not answer a GET (window.__pramanaDemo.misses),
  - the story does not show on screen: Guru's misconception reasoning, the two enrolled students, the parent's message.
Needs Google Chrome and the Python packages httpx and websockets (both used by the backend tests already).
"""
from __future__ import annotations

import asyncio
import base64
import functools
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
CHROME = os.environ.get("CHROME", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FONT_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Static(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_head(self):                       # single-page app: unknown paths get index.html, /api gets a 404
        path = self.translate_path(self.path)
        if not self.path.startswith("/api/") and not os.path.exists(path):
            self.path = "/index.html"
        return super().send_head()


class CDP:
    def __init__(self, ws):
        self.ws, self.n, self.errors, self.requests = ws, 0, [], []

    def _event(self, m):
        meth = m.get("method")
        p = m.get("params", {})
        if meth == "Runtime.exceptionThrown":
            self.errors.append("EXCEPTION " + p["exceptionDetails"].get("exception", {}).get("description", p["exceptionDetails"].get("text", ""))[:300])
        elif meth == "Runtime.consoleAPICalled" and p["type"] == "error":
            self.errors.append("console.error " + " ".join(str(a.get("value", a.get("description", "")))[:200] for a in p["args"]))
        elif meth == "Network.requestWillBeSent":
            self.requests.append(p["request"]["url"])

    async def call(self, method, params=None):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            m = json.loads(await self.ws.recv())
            if m.get("id") == mid:
                return m.get("result", {})
            self._event(m)

    async def js(self, expr):
        r = await self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        return r.get("result", {}).get("value")

    async def idle(self, s):
        end = time.time() + s
        while time.time() < end:
            try:
                self._event(json.loads(await asyncio.wait_for(self.ws.recv(), timeout=max(0.05, end - time.time()))))
            except asyncio.TimeoutError:
                break


STEP = """JSON.stringify((() => {
  const pop = document.querySelector('.demo-pop'); if (!pop) return null
  const btns = [...pop.querySelectorAll('.demo-controls button')].map(b => b.innerText.trim())
  return { title: (pop.querySelector('h3') || {}).innerText, step: (pop.querySelector('small') || {}).innerText, buttons: btns,
           missing: !!pop.querySelector('.note.info'), summary: pop.classList.contains('summary'),
           blocked: !!pop.querySelector('.demo-play'), overflow: document.documentElement.scrollWidth > innerWidth + 1 }
})())"""
CLICK = "(() => { const b = [...document.querySelectorAll('.demo-pop .demo-controls button')].find(b => b.innerText.trim() === %s); if (b) { b.click(); return true } return false })()"


async def run_width(c: CDP, base: str, width: int, sound: bool) -> dict:
    await c.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 860 if width > 500 else 760, "deviceScaleFactor": 1, "mobile": width < 500})
    await c.call("Page.navigate", {"url": base + "/"})
    await c.idle(2.5)
    await c.js("sessionStorage.clear(); localStorage.clear(); true")
    await c.call("Page.navigate", {"url": base + "/"})
    await c.idle(2.5)
    started = await c.js("(() => { const b = [...document.querySelectorAll('.demo-entry button')].find(b => b.innerText.includes('full tour')); if (!b) return false; b.click(); return true })()")
    out = {"width": width, "sound": sound, "steps": [], "problems": []}
    if not started:
        out["problems"].append("no 'Start the full tour' button on the Welcome screen")
        return out
    c.requests.clear()                         # from here on, the demo: the Welcome screen before it is the real app
    await c.idle(2.0)
    if not sound:
        await c.js(CLICK % json.dumps("Sound on"))
    seen = set()
    for _ in range(60):
        st = None
        t0 = time.time()
        while time.time() - t0 < 150:              # a step's action (audio) can take a while with sound on
            st = json.loads(await c.js(STEP) or "null")
            if st and st["blocked"]:
                await c.js("document.querySelector('.demo-play').click()")
            if st and ("Next" in st["buttons"] or "Finish" in st["buttons"] or st["summary"]):
                break
            await c.idle(0.5)
        if not st:
            out["problems"].append("the tour popup disappeared")
            break
        if not ("Next" in st["buttons"] or "Finish" in st["buttons"] or st["summary"]):
            out["problems"].append(f"step never finished: {st['title']}")
            break
        if st["overflow"]:
            out["problems"].append(f"horizontal scroll on: {st['title']}")
        out["steps"].append({"title": st["title"], "missing_target": st["missing"]})
        if os.environ.get("DEMO_SMOKE_SHOTS"):           # optional: a screenshot of every step, for review
            shot = await c.call("Page.captureScreenshot", {"format": "png"})
            d = Path(os.environ["DEMO_SMOKE_SHOTS"]); d.mkdir(parents=True, exist_ok=True)
            (d / f"{width}-{len(out['steps']):02d}.png").write_bytes(base64.b64decode(shot["data"]))
        checks = {
            "A typical mistake": "document.body.innerText.includes('Treats the percentage as the amount')",
            "Add two new students": "document.body.innerText.includes('Nikhil Rao') && document.body.innerText.includes('Pooja Nair')",
            "Messages": "document.body.innerText.includes('shukravaar ko school nahi aa payegi')",
        }
        if st["title"] in checks and st["title"] not in seen and not await c.js(checks[st["title"]]):
            out["problems"].append(f"story not on screen at: {st['title']}")
        seen.add(st["title"])
        if st["summary"]:
            break
        await c.js(CLICK % json.dumps("Next"))
        await c.idle(0.8)
    misses = await c.js("JSON.stringify((window.__pramanaDemo || {}).misses || [])")
    if misses and json.loads(misses):
        out["problems"].append(f"demo router could not answer: {sorted(set(json.loads(misses)))}")
    if not out["steps"] or not any(s for s in out["steps"] if s["title"] == "That’s the tour"):
        out["problems"].append("the tour did not reach the summary")
    return out


async def main(quick: bool):
    if not (DIST / "index.html").exists():
        sys.exit("Build the frontend first: cd frontend && npm run build")
    port = free_port()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Static, directory=str(DIST)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    cdp_port = free_port()
    prof = tempfile.mkdtemp(prefix="demo-smoke-")
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={cdp_port}", f"--user-data-dir={prof}", "--no-first-run",
                             "--disable-gpu", "--mute-audio", "--autoplay-policy=no-user-gesture-required", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = []
    try:
        for _ in range(60):
            try:
                page = next(t for t in httpx.get(f"http://127.0.0.1:{cdp_port}/json").json() if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.25)
        async with connect(page["webSocketDebuggerUrl"], max_size=None, ping_interval=None) as ws:
            c = CDP(ws)
            for m in ("Page.enable", "Runtime.enable", "Network.enable"):
                await c.call(m)
            widths = [(1366, False)] if quick else [(360, False), (768, False), (1366, True)]
            for w, sound in widths:
                c.errors = []
                c.requests.clear()
                r = await run_width(c, base, w, sound)
                api = [u for u in c.requests if "/api/" in u]
                external = [u for u in c.requests if not u.startswith(base) and not u.startswith("data:") and not u.startswith("blob:")
                            and not any(h in u for h in FONT_HOSTS)]
                if api:
                    r["problems"].append(f"requests to /api: {api[:5]}")
                if external:
                    r["problems"].append(f"requests to other sites: {external[:5]}")
                if c.errors:
                    r["problems"].append(f"console errors: {c.errors[:5]}")
                r["requests"] = {"total": len(c.requests), "api": len(api), "external_non_font": len(external),
                                 "fonts": len([u for u in c.requests if any(h in u for h in FONT_HOSTS)])}
                results.append(r)
    finally:
        if os.name == "nt":                            # Chrome starts helper processes: close the whole tree
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.terminate()
        httpd.shutdown()
    ok = all(not r["problems"] for r in results)
    for r in results:
        print(f"{r['width']} px{' (sound on)' if r['sound'] else ''}: {len(r['steps'])} steps, "
              f"{sum(s['missing_target'] for s in r['steps'])} without a visible target, requests {r['requests']}")
        for p in r["problems"]:
            print("   PROBLEM:", p)
    print("PASS" if ok else "FAIL")
    if os.environ.get("DEMO_SMOKE_REPORT"):           # optional: a JSON report for review
        Path(os.environ["DEMO_SMOKE_REPORT"]).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    from websockets.exceptions import ConnectionClosedError
    try:
        asyncio.run(main("--quick" in sys.argv))
    except ConnectionClosedError:                      # headless Chrome sometimes drops its DevTools socket at start-up
        print("Chrome closed the DevTools connection; trying once more.")
        asyncio.run(main("--quick" in sys.argv))
