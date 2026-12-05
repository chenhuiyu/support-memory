"""Screenshot the v4 UI for visual review (dev tool, not part of the demo).

Usage:  .venv/bin/python scripts/screenshot_ui.py
Writes PNGs to docs/demo-video/shots/ (gitignored via docs/demo-video/).
Starts the UI on PORT 8001 by default (8000 is often taken in this
environment); override with PORT env var.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "demo-video" / "shots"
PORT = os.environ.get("PORT", "8001")
URL = f"http://127.0.0.1:{PORT}/"


def wait_server(timeout: int = 30) -> None:
    for _ in range(timeout * 2):
        try:
            with urllib.request.urlopen(URL + "api/status", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("server did not start")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # Clean offline seed so the UI opens on 4 validated fixes.
    local_state = ROOT / "data" / "local_datapack.json"
    if local_state.exists():
        local_state.unlink()
    server = subprocess.Popen(
        [sys.executable, "src/app.py"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "PORT": PORT},
    )
    try:
        wait_server()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(URL, wait_until="networkidle")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "desktop-hero.png"))
            page.locator("#mode-live").click()
            page.wait_for_timeout(1500)
            page.locator("#run-demo").click()
            page.wait_for_selector("#run-demo:not([disabled])", timeout=90000)
            page.wait_for_timeout(4000)
            page.locator("#activity").scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "desktop-demo.png"))
            page.locator("#graph-svg").scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            box = page.locator("#graph-svg .g-node").first.bounding_box()
            print("graph nodes:", page.locator("#graph-svg .g-node").count(), "box:", box)
            if box:
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / "desktop-graph.png"))
            page.locator(".vs-panel").scroll_into_view_if_needed()
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / "desktop-vs.png"))
            page.close()
            m = browser.new_page(viewport={"width": 390, "height": 844})
            m.goto(URL, wait_until="networkidle")
            m.wait_for_timeout(2500)
            m.screenshot(path=str(OUT / "mobile-hero.png"))
            m.locator("#run-demo").click()
            m.wait_for_selector("#run-demo:not([disabled])", timeout=90000)
            m.wait_for_timeout(3000)
            m.screenshot(path=str(OUT / "mobile-demo.png"))
            m.close()
            browser.close()
        print("shots in", OUT)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
