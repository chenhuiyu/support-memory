# Demo script — Support Memory v5 — Momo cute edition (UI-based, ~1:40, for the submission video)

Record the v5 web UI running at `http://127.0.0.1:8001` (start it with
`PORT=8001 python3 src/app.py` — port 8000 is often taken in this
environment). No facecam needed; speak over the screen, in English,
following the timings below. Total: ~2:30, well under the 5-minute
limit. The video is recorded by `python3 scripts/record_demo.py`
→ `docs/demo-video/support-memory-demo-v5.webm` (captions baked in).

Before recording, click **Live Meko** in the mode toggle so the badge
reads "live" — the demo then runs against the real Meko datapack (the
video shows the badge, so the live claim is visible on screen). Run
`python3 src/demo.py --live` once beforehand to confirm the live
datapack is in its clean seed state (4 fixes).

## The story (one line)

"One agent fixes it on Monday. On Friday, another agent starts from
zero — unless they share a memory."

## 0:00–0:12 — Cinematic opening (Impact, 25%)

On screen: the hero — "Never solve it twice." and the counting stats.

> "One agent fixes a damaged-item refund on Monday. On Friday, another
> agent gets the same issue, starts from zero, and gives a slightly
> different answer. The knowledge exists — it just isn't shared.
> Support Memory fixes that: three agents, one shared memory, built
> on Meko."

## 0:12–0:22 — Live proof (Use of Meko, 30%)

On screen: click **Live Meko**; the badge flips to Live Meko.

> "This is live — see the badge. Triage searches Meko before it
> diagnoses anything. Resolver reuses a validated fix, or drafts a new
> one. And a human reviewer is the only one who can write a fix into
> memory. Agents learn from each other — but they can never poison
> each other's memory with a guess."

## 0:22–1:00 — The 4-step demo (Use of Meko, 30%)

Click **Run the 4-step demo**. Let the steps animate; pause on each.

> "Step one: a customer reports a damaged mug and wants a refund.
> Triage searches Meko first, finds validated fix T-001 — score 0.76,
> validated by a support lead. Resolver reuses it verbatim — look at
> the trace: source ticket, validator, tokens sent. It didn't
> re-diagnose anything. The memory card pulses when it's reused."
>
> "Step two is new: a promo code that says invalid. Meko has no
> validated fix, so the Resolver drafts one — and the draft lands in
> the human review queue, clearly labelled unvalidated. A human
> corrects it: the code needs a $50 minimum spend and excludes sale
> items. Only that corrected fix is saved to Meko."
>
> "Step three: the same promo issue, ten minutes later. This time
> Triage finds the fix we just saved, and it's solved instantly."

On screen: the review queue while the draft is there; the memory
panel after the save (5 fixes, T-NEW-1 listed with its validator).
The recording also resolves a login issue live to show the queue
approve-and-save beat.

## 1:00–1:40 — Memory graph + before/after (Innovation, 15%)

Scroll to **Memory graph & timeline**, hover a node.

> "This is the memory itself, as a graph: fixes, tickets, validators,
> agents — hover a node and its edges light up, every edge cites a
> ticket. And memory goes stale. Our returns policy changed to v3.3 —
> a photo is now required before a refund, and the 10% offer is gone —
> so the old T-001 fix is flagged stale and is never silently reused.
> A human re-validates it, and only then does it come back."

On screen: the graph (hover lights up the Resolver node's edges) and
the timeline; then the **Before Meko vs with Meko** panel.

> "Same issues, two ways. Without Meko: nothing reused, 2,631 tokens,
> 54 minutes. With Meko: all three reused, 270 tokens, 15 minutes.
> That's the whole point."

## 1:40–2:10 — Metrics, counting up (Technical, 20%)

On screen: the Metrics panel — numbers count up.

> "Across the demo loop: two out of three issues solved from memory,
> 198 tokens sent instead of 2,383 by stuffing the full history every
> time — 92% fewer — and about 26 minutes saved."

## 2:10–2:30 — Close

On screen: back to the hero.

> "Support Memory. Three agents, one Meko datapack, and a memory that
> stays honest — validated by humans, audited end to end, and never
> solved twice. Code and setup are on GitHub, link in the description."

## Checklist before recording

- [ ] Start the UI: `PORT=8001 python3 src/app.py` → `http://127.0.0.1:8001`.
- [ ] Click **Live Meko**; confirm the badge says live and the memory
      panel shows 4 fixes (clean seed). If it shows 5, run
      `python3 src/demo.py --live` once to reset it.
- [ ] Record with `python3 scripts/record_demo.py`; keep the video
      under 5 minutes (target ~2:30).
- [ ] Upload the repo to a public GitHub repo first, so the video
      description can link it.
- [ ] After recording, the live datapack ends with T-NEW-1 (and the
      login fix) saved by the demo — run `python3 src/demo.py --live`
      once to leave it in the clean seed state (4 fixes).
