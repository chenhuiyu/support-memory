# Demo script — Support Memory (UI-based, ~4 minutes, for the submission video)

Record the web UI running at `http://127.0.0.1:8000` (start it with
`python3 src/app.py`). No facecam needed; speak over the screen, in
English, following the timings below. Total: ~4:00, leaving margin
under the 5-minute limit. Before recording, click **Live Meko** in the
mode toggle so the badge reads "live" — the demo then runs against the
real Meko datapack (the video shows the badge, so the live claim is
visible on screen). Run `python3 src/demo.py --live` once beforehand
to confirm the live datapack is in its clean seed state (4 fixes).

## 0:00–0:25 — The problem (Impact, 25%)

On screen: the UI, ticket stream on the left.

> "Every support team has this problem. One agent fixes a damaged-item
> refund on Monday. On Friday, another agent gets the same issue,
> starts from zero, and gives a slightly different answer. The
> knowledge exists — it just isn't shared. Support Memory fixes that:
> three agents, one shared memory, built on Meko."

## 0:25–0:55 — The architecture (Use of Meko, 30%)

On screen: the three columns — tickets, agent activity, shared memory.

> "Triage searches Meko before it diagnoses anything. Resolver reuses
> a validated fix, or drafts a new one. And a human reviewer is the
> only one who can write a fix into memory. So agents learn from each
> other — but they can never poison each other's memory with a guess.
> Everything you see here is one Meko datapack, live — see the badge
> up top."

## 0:55–1:50 — Run the 4-step demo (Use of Meko, 30%)

Click **Run the 4-step demo**. Let the steps animate; pause on each.

> "Step one: a customer reports a damaged mug and wants a refund.
> Triage searches Meko first, finds validated fix T-001, validated by
> a support lead. Resolver reuses it verbatim — look at the trace:
> source ticket, validator, tokens sent. It didn't re-diagnose
> anything."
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

## 1:50–2:40 — Memory graph + stale memory (Innovation, 15%)

Scroll to **Memory graph & timeline**.

> "This is the memory itself, as a graph: fixes, tickets, validators,
> agents — every edge cites a ticket. And memory goes stale. Our
> returns policy changed to v3.3 — a photo is now required before a
> refund, and the 10% offer is gone — so the old T-001 fix is flagged
> stale and is never silently reused. A human re-validates it, and
> only then does it come back."

On screen: the graph (16 nodes, 26 edges) and the timeline; if the
stale badge is visible on T-001, point at it.

## 2:40–3:30 — Metrics + what-if (Technical, 20%)

On screen: the Metrics panel and the token chart.

> "Across the demo: two out of three issues solved from memory, 198
> tokens sent instead of 2,383 by stuffing the full history every
> time — 92% fewer — and about 26 minutes saved. And the what-if: the
> same issues without Meko would be zero reused, 2,631 tokens, 54
> minutes. That's the whole point — one agent's learning becomes every
> agent's advantage."

## 3:30–4:00 — Close

On screen: the full UI, metrics panel.

> "Support Memory. Three agents, one Meko datapack, and a memory that
> stays honest — validated by humans, audited end to end, and never
> solved twice. Code and setup are on GitHub, link in the description."

## Checklist before recording

- [ ] Start the UI: `python3 src/app.py` → `http://127.0.0.1:8000`.
- [ ] Click **Live Meko**; confirm the badge says live and the memory
      panel shows 4 fixes (clean seed). If it shows 5, run
      `python3 src/demo.py --live` once to reset it.
- [ ] Record in one take; the script is timed to the actual UI.
- [ ] Keep the video under 5 minutes (target ~4:00).
- [ ] Upload the repo to a public GitHub repo first, so the video
      description can link it.
- [ ] After recording, the live datapack ends with T-NEW-1 saved by
      the demo — run `python3 src/demo.py --live` once to leave it in
      the clean seed state (4 fixes).
