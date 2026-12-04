"""Record the Support Memory demo video with headless Chromium.

Runs the real UI (python3 src/app.py) in live Meko mode, drives it
with Playwright against the system Chromium, and records the screen
to docs/demo-video/support-memory-demo.webm (Playwright video).

Captions are overlaid on the page itself (a fixed bar at the bottom),
so the video is understandable without audio.

Requirements (one-off):
    <repo>/.venv/bin/pip install playwright
    Chromium at /opt/meta-chromium/chrome (or set CHROME_PATH)

Usage:
    python3 scripts/record_demo.py
    # then check docs/demo-video/support-memory-demo.webm
    # (ffprobe it for duration; target < 5:00)

After recording, the live datapack holds the demo's learned fix
(T-NEW-1) — reset it with:
    python3 -c "import sys; sys.path.insert(0,'src'); from meko_client import MekoClient; c=MekoClient(live=True); print('deleted', c.reset_live_demo_state())"
    python3 src/seed_live.py   # expect added=0 skipped=4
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
# Browser: Playwright's own Chromium (downloaded via
# `.venv/bin/python -m playwright install chromium`) by default;
# override with CHROME_PATH. The system /opt/meta-chromium/chrome is
# a Muse build that refuses to start under Playwright.
CHROME = os.environ.get("CHROME_PATH", "")
URL = "http://127.0.0.1:8000/"

CAPTION_CSS = """
#demo-caption{position:fixed;left:0;right:0;bottom:0;z-index:9999;
background:rgba(10,12,20,.92);color:#f5f7fa;font:600 19px/1.45 system-ui,sans-serif;
padding:14px 28px;text-align:center;border-top:2px solid #7c5cff}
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
    # Clean offline seed so the UI opens on 4 validated fixes, not on
    # leftovers from an earlier terminal demo run.
    local_state = ROOT / "data" / "local_datapack.json"
    if local_state.exists():
        local_state.unlink()
    server = subprocess.Popen(
        [sys.executable, "src/app.py"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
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
                viewport={"width": 1280, "height": 800},
                record_video_dir=str(VIDEO_DIR),
                record_video_size={"width": 1280, "height": 800},
            )
            page = ctx.new_page()
            page.add_init_script(
                f"const s=document.createElement('style');"
                f"s.textContent={CAPTION_CSS!r};"
                f"document.addEventListener('DOMContentLoaded',()=>document.head.appendChild(s));"
            )
            page.goto(URL, wait_until="networkidle")
            page.wait_for_timeout(1000)

            caption(page, "Support Memory — three agents, one shared memory, built on Meko.")
            page.wait_for_timeout(5000)

            page.click("#mode-live")
            page.wait_for_selector("#mode-badge:text-matches('live', 'i')", timeout=30000)
            caption(page, "Live Meko: the badge up top proves this is the real datapack, not a mock.")
            page.wait_for_timeout(4000)

            caption(page, "Run the 4-step demo: a repeat issue, a new issue, a human correction, instant reuse.")
            page.click("#run-demo")
            page.wait_for_timeout(6000)

            caption(page, "Step 1–2: damaged mug, refund. Triage searched Meko first and found validated fix T-001.")
            page.locator("#activity").scroll_into_view_if_needed()
            page.wait_for_timeout(8000)

            caption(page, "The trace shows the source ticket, the human validator, and the tokens sent.")
            page.locator("#memory-list").scroll_into_view_if_needed()
            page.wait_for_timeout(8000)

            caption(page, "Step 3: a brand-new issue — no validated fix, so the draft goes to a human.")
            page.locator("#issue-input").fill(
                "I cannot log in — the reset-password email never arrives."
            )
            page.locator("#compose button[type='submit']").click()
            page.wait_for_timeout(5000)
            page.locator("#review-queue").scroll_into_view_if_needed()
            page.wait_for_timeout(6000)

            caption(page, "A human corrects the draft — only the corrected fix is saved to Meko.")
            save_btn = page.locator("#review-queue .btn-save").first
            if save_btn.is_visible():
                save_btn.click()
                page.wait_for_timeout(5000)

            caption(page, "Memory graph: every fix, ticket, validator and agent — every edge cites a ticket.")
            page.locator("#graph").scroll_into_view_if_needed()
            page.wait_for_timeout(9000)

            caption(page, "Metrics: 2 of 3 issues solved from memory, 92% fewer tokens, ~26 minutes saved.")
            page.locator("#metric-cards").scroll_into_view_if_needed()
            page.wait_for_timeout(9000)

            caption(page, "Support Memory — one agent's learning becomes every agent's advantage.")
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(6000)

            video_path = page.video.path() if page.video else None
            ctx.close()
            browser.close()
            if video_path:
                stable = VIDEO_DIR / "support-memory-demo.webm"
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
