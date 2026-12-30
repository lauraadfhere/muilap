import base64
import json
import subprocess
import sys
import tempfile
import shutil
import time
import urllib.request
from pathlib import Path

import websocket

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def send(ws, method, params=None, _counter=[0]):
    _counter[0] += 1
    ident = _counter[0]
    ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == ident:
            if "error" in msg:
                raise RuntimeError(msg["error"])
            return msg.get("result", {})


def capture(url, output, width=390, height=1200, mobile=True, wait=5.0, click_selector=None):
    port = 9333
    profile = tempfile.mkdtemp(prefix="muilap-chrome-profile-")
    proc = subprocess.Popen([
        CHROME,
        "--headless",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        version = None
        for _ in range(80):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=0.3) as response:
                    version = json.loads(response.read().decode())
                break
            except Exception:
                time.sleep(0.1)
        if not version:
            raise RuntimeError("Chrome DevTools endpoint did not start")
        request = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(request, timeout=3) as response:
            target = json.loads(response.read().decode())
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=15)
        try:
            send(ws, "Page.enable")
            send(ws, "Runtime.enable")
            send(ws, "Emulation.setDeviceMetricsOverride", {
                "width": width,
                "height": height,
                "deviceScaleFactor": 1,
                "mobile": mobile,
            })
            send(ws, "Page.navigate", {"url": url})
            time.sleep(wait)
            if click_selector:
                send(ws, "Runtime.evaluate", {"expression": f"document.querySelector({json.dumps(click_selector)})?.click()"})
                time.sleep(0.6)
            metrics = send(ws, "Runtime.evaluate", {
                "expression": """JSON.stringify({
                  innerWidth: window.innerWidth,
                  scrollWidth: document.documentElement.scrollWidth,
                  bodyScrollWidth: document.body.scrollWidth,
                  overflowX: document.documentElement.scrollWidth > window.innerWidth,
                  header: document.querySelector('.publisher-header')?.getBoundingClientRect().width,
                  navOpenPossible: !!document.querySelector('#navToggle'),
                  logo: document.querySelector('.brand-logo img')?.getBoundingClientRect().width,
                  menuButton: document.querySelector('#navToggle')?.getBoundingClientRect().width,
                  benchmarkButton: document.querySelector('.benchmark-button')?.getBoundingClientRect().width,
                  font: getComputedStyle(document.querySelector('.page-title')).fontFamily,
                  activeNavBackground: getComputedStyle(document.querySelector('.header-nav a.active')).backgroundColor,
                  panels: Array.from(document.querySelectorAll('.panel')).slice(0,3).map(x => x.getBoundingClientRect().width)
                })""",
                "returnByValue": True,
            })["result"]["value"]
            shot = send(ws, "Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            Path(output).write_bytes(base64.b64decode(shot["data"]))
            print(metrics)
        finally:
            ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    capture(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 390, int(sys.argv[4]) if len(sys.argv) > 4 else 1200, click_selector=(sys.argv[5] if len(sys.argv) > 5 else None))
