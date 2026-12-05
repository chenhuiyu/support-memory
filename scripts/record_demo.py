"""Record the Support Memory v5 demo video with headless Chromium.

Runs the real v5 UI (python3 src/app.py) in live Meko mode, drives it
with Playwright against Playwright's own Chromium, and records the
screen to docs/demo-video/support-memory-demo-v5.webm.

Captions are overlaid on the page itself (a fixed bar at the bottom,
peach border to match the v5 cute theme), so the video is understandable
without audio. Target length ~2:30, hard limit under 5:00.

The UI runs on PORT 8001 by default (8000 is often taken by another
local server in this environment); override with PORT env var.

Requirements (one-off):
    <repo>/.venv/bin/pip install playwright
    <repo>/.venv/bin/python -m playwright install chromium

Usage:
    python3 scripts/record_demo.py
    # then check docs/demo-video/support-memory-demo-v5.webm
    # (ffprobe it for duration; target ~2:30, < 5:00)

After recording, the live datapack holds the demo's learned fix
(T-NEW-1, plus a login fix from the review-queue beat) — reset it with:
    python3 src/demo.py --live     # leaves the datapack in clean seed state
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_DIR = ROOT / "docs" / "demo-video"
PORT = os.environ.get("PORT", "8001")
URL = f"http://127.0.0.1:{PORT}/"
# Browser: Playwright's own Chromium (downloaded via
# `.venv/bin/python -m playwright install chromium`) by default;
# override with CHROME_PATH. The system /opt/meta-chromium/chrome is
# a Muse build that refuses to start under Playwright.
CHROME = os.environ.get("CHROME_PATH", "")

CAPTION_CSS = """
#demo-caption{position:fixed;left:0;right:0;bottom:0;z-index:9999;
background:rgba(255,247,239,.96);color:#4a3b32;font:800 20px/1.45 system-ui,sans-serif;
padding:15px 30px;text-align:center;border-top:3px solid #ff8a70}
"""


def caption(page, text: str) -> None:
    page.evaluate(
        """(t) => { let el = document.getElementById('demo-caption');
        if (!el) { el = document.createElement('div');
        el.id = 'demo-caption'; document.body.appendChild(el); }
        el.textContent = t; }""",
        text,
    )


def wait_for_server(timeout: int = 30) -> None:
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
    from playwright.sync_api import sync_playwright

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    # Clean offline seed so the UI opens on 4 validated fixes.
    local_state = ROOT / "data" / "local_datapack.json"
    if local_state.exists():
        local_state.unlink()
    server = subprocess.Popen(
        [sys.executable, "src/app.py"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "PORT": PORT},
    )
    try:
        wait_for_server()
        with sync_playwright() as p:
            launch_kwargs: dict = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-dev-shm-usage"],
            }
            if CHROME:
                launch_kwargs["executable_path"] = CHROME
            browser = p.chromium.launch(**launch_kwargs)
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 900},
                record_video_dir=str(VIDEO_DIR),
                record_video_size={"width": 1440, "height": 900},
            )
            page = ctx.new_page()
            page.add_init_script(
                f"const s=document.createElement('style');"
                f"s.textContent={CAPTION_CSS!r};"
                f"document.addEventListener('DOMContentLoaded',()=>document.head.appendChild(s));"
            )
            page.goto(URL, wait_until="networkidle")
            page.wait_for_timeout(2600)

            # 0:00 — cinematic opening on the hero
            caption(page, "One agent fixes it on Monday. On Friday, another agent starts from zero.")
            page.wait_for_timeout(4500)
            caption(page, "Meet Momo — three agents, one shared memory, built on Meko.")
            page.locator(".hero-stats").scroll_into_view_if_needed()
            page.wait_for_timeout(3500)

            # 0:12 — live badge
            page.click("#mode-live")
            page.wait_for_selector("#mode-badge:text-matches('live', 'i')", timeout=30000)
            caption(page, "Live Meko — the badge proves this is the real datapack, not a mock.")
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(2500)

            # 0:22 — run the demo (live MCP reset+seed is slow; wait for the button)
            caption(page, "Watch: a repeat issue, a new issue, a human correction — then instant reuse.")
            page.click("#run-demo")
            page.wait_for_selector("#run-demo:not([disabled])", timeout=90000)
            page.locator("#activity").scroll_into_view_if_needed()
            caption(page, "Step 1: damaged mug, refund. Triage searched Meko first — validated fix T-001, score 0.76.")
            page.wait_for_timeout(5000)

            # 0:50 — provenance + tokens
            caption(page, "The trace cites the source ticket, the human validator, and the tokens sent.")
            page.wait_for_timeout(5000)

            # 1:00 — the human correction becomes memory (review queue beat)
            caption(page, "A brand-new issue has no fix yet — so the draft goes to a human, not into memory.")
            page.locator("#issue-input").fill(
                "I cannot log in — the reset-password email never arrives."
            )
            page.locator("#compose button[type='submit']").click()
            page.wait_for_timeout(4000)
            page.locator("#review-queue").scroll_into_view_if_needed()
            caption(page, "A human corrects the draft — only the corrected fix is saved to Meko.")
            page.wait_for_timeout(3500)
            save_btn = page.locator("#review-queue .btn-save").first
            if save_btn.is_visible():
                save_btn.click()
                page.wait_for_timeout(3500)

            # 1:25 — interactive memory graph
            caption(page, "The memory itself, as a graph — hover a node and its edges light up.")
            page.locator("#graph-svg").scroll_into_view_if_needed()
            page.wait_for_timeout(1000)
            box = page.locator("#graph-svg .g-node").first.bounding_box()
            if box:
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_timeout(6000)

            # 1:40 — before / after + metrics, counting up
            caption(page, "Same issues without Meko: 0 reused, 2,631 tokens, 54 minutes. With Meko: 3 of 3, 270 tokens, 15 minutes.")
            page.locator(".vs-panel").scroll_into_view_if_needed()
            page.wait_for_timeout(7000)
            caption(page, "Demo loop: 2 of 3 issues solved from memory — 92% fewer tokens, ~26 minutes saved.")
            page.locator("#metric-cards").scroll_into_view_if_needed()
            page.wait_for_timeout(7000)

            # 2:05 — close on the hero
            caption(page, "Support Memory — one agent's learning becomes every agent's advantage.")
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(5000)

            video_path = page.video.path() if page.video else None
            ctx.close()
            browser.close()
            if video_path:
                stable = VIDEO_DIR / "support-memory-demo-v5.webm"
                if stable.exists():
                    stable.unlink()
                Path(video_path).rename(stable)
                print(f"Video: {stable}")
            else:
                print("Video: (none recorded)")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
