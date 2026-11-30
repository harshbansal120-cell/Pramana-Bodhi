"""Overflow check for deck.html in headless Chrome: content past its slide, boxes clipping text, footer collisions."""
import asyncio, json, subprocess, tempfile, time, pathlib, socket
import httpx
from websockets.asyncio.client import connect

HERE = pathlib.Path(__file__).parent
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
JS = r"""
JSON.stringify([...document.querySelectorAll('section.slide')].map((s, i) => {
  const r = s.getBoundingClientRect(); const out = [];
  const content = s.querySelector('.content'); const foot = s.querySelector('footer.sources');
  const kids = [...s.querySelectorAll('.content *')];
  let maxBottom = 0;
  for (const k of kids) { const b = k.getBoundingClientRect(); if (b.height) maxBottom = Math.max(maxBottom, b.bottom); if (b.right > r.right - 20) out.push('right:' + k.className + ':' + (k.innerText||'').slice(0,30)) }
  const limit = foot ? foot.getBoundingClientRect().top : r.bottom - 30;
  if (maxBottom > limit + 1) out.push('content overflows by ' + Math.round(maxBottom - limit) + 'px');
  for (const k of s.querySelectorAll('.card, .col, .stat, .box, .flow li, td')) { if (k.scrollHeight > k.clientHeight + 2) out.push('clipped:' + k.className + ':' + (k.innerText||'').slice(0,30)) }
  return { slide: i + 1, problems: out.slice(0, 6), slack: Math.round(limit - maxBottom), zoom: s.dataset.zoom }
}))
"""

def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

async def main():
    p = port()
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={p}", f"--user-data-dir={tempfile.mkdtemp()}", "--disable-gpu", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                page = next(t for t in httpx.get(f"http://127.0.0.1:{p}/json").json() if t["type"] == "page"); break
            except Exception: time.sleep(0.25)
        async with connect(page["webSocketDebuggerUrl"], max_size=None, ping_interval=None) as ws:
            n = 0
            async def call(m, params=None):
                nonlocal n; n += 1; mid = n
                await ws.send(json.dumps({"id": mid, "method": m, "params": params or {}}))
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == mid: return r.get("result", {})
            await call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 720, "deviceScaleFactor": 1, "mobile": False})
            await call("Emulation.setEmulatedMedia", {"media": "print"})
            await call("Page.navigate", {"url": (HERE / "deck.html").as_uri()})
            await asyncio.sleep(2)
            r = await call("Runtime.evaluate", {"expression": JS, "returnByValue": True})
            for row in json.loads(r["result"]["value"]):
                print(row["slide"], "zoom", row.get("zoom"), "slack", row["slack"], row["problems"])
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)

asyncio.run(main())
