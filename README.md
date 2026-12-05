# Support Memory — ContextCon Theme 02: "Never Solve It Twice"

A multi-agent support desk for an e-commerce store, where agents share
memory through Meko so a solved issue is never solved twice.

**Hackathon:** ContextCon: Remember Everything (HackerEarth, YugabyteDB /
Meko). $10,000 prize pool. Submissions due **Jan 17, 2027 11:59 PM PT
(Jan 18, 2027 15:59 SGT)**. Every project must use Meko as its context
layer.

**Status — v4 (2026-12-05):** visual redesign for wow — "memory mint"
design system, cinematic hero with counting stats, Before/After Meko
panel, interactive SVG memory graph (hover a node, its edges light
up), memory-hit pulse/glow, animated token bars. New demo video
`docs/demo-video/support-memory-demo-v4.webm` (90 s, live mode,
captions baked in; re-record with `python3 scripts/record_demo.py`).
Tests 20/20, live demo verified (reuse 2/3, 198 vs 2,383 tokens,
92% fewer), live datapack left in clean seed state (4 fixes).
Remaining before submission: push the new commits to the public
GitHub repo (see below) and submit on HackerEarth with the repo +
video links. The v3 video is kept at
`docs/demo-video/support-memory-demo.webm`.

## The problem

Every support agent keeps its own history. One agent fixes a damaged-item
refund on Monday; on Friday another agent re-diagnoses the same issue from
scratch, gives a slightly different answer, and takes 3× as long. The
knowledge exists — it just isn't shared.

## What this builds

Three agents share **one Meko datapack**:

| Agent | Job |
|---|---|
| **Triage** | Searches Meko memory **first**, before any diagnosis. |
| **Resolver** | Reuses a validated fix (citing its source ticket), or drafts a new fix when memory has nothing. |
| **Reviewer** (human-in-the-loop) | Approves or corrects a draft. Only a corrected fix is written back to Meko. |

Core loop (run it with `python3 src/demo.py`):

1. A repeat issue arrives — damaged-item refund. Triage finds validated
   fix `T-001` in Meko.
2. Resolver reuses it verbatim, with provenance (source ticket + human
   validator), instead of re-diagnosing.
3. A new issue arrives — promo code `WELCOME10` not applying. No
   validated fix exists, so Resolver drafts one, a human corrects it
   (the code needs a $50 minimum spend and excludes sale items), and
   the corrected fix is saved to Meko.
4. The same promo issue arrives again — solved instantly from memory.

## How Meko is used

- **One datapack, one context layer:** `support_memory_datapack`. All
  three agents read and write the same memory — no per-agent silos.
- **Conversations + memory + knowledge + traces:** every answer carries
  a decision trace — what was searched, what was found, who validated
  it, and how many tokens were sent.
- **Measured, not claimed:** the demo prints reuse rate, tokens sent
  with Meko vs stuffing the full history, and the seed-data resolution
  times (new issue ~18 min, reused fix ~5 min).

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

## How to run the demo

No paid APIs, no keys, no external accounts. Python 3.10+ only.

```bash
cd contextcon-support-memory
python3 src/demo.py            # offline, local fallback (default)
python3 src/demo.py --live     # live Meko (needs .env, see below)
python3 src/demo.py --features # + stale-memory detection (see below)
```

Expected: the 4-step loop runs in the terminal and prints the metrics
and a decision trace for every answer. Each run starts from the clean
seed (the demo resets `data/local_datapack.json` at startup, so step 3
is genuinely a new issue every time); the learned fix is written to
that file during the run. In `--live` mode the demo also resets the
live datapack first (deletes the learned `T-NEW-1` fix, if any) and
ensures the 4 validated seed fixes are present, so step 3 is genuinely
new on every live run too. `--live` with no credentials configured
refuses to run instead of silently falling back.

## Web UI (v4)

A dark, single-page support desk with a "memory mint" (#35f2a0)
design system. One command, no build step:

```bash
pip install -r requirements.txt   # fastapi + uvicorn (already in .venv/)
PORT=8001 python3 src/app.py     # -> http://127.0.0.1:8001 (8000 is often taken here; PORT env var overrides)
```

- **Hero:** "Never solve it twice." with counting stats (67% reuse,
  92% fewer tokens, ~26 min saved, validated-fix count from the live
  datapack) and a **Before Meko vs with Meko** panel (same 3 issues,
  real runs: 0/3, 2,631 tokens, 54 min vs 3/3, 270 tokens, 15 min).
- **Left:** incoming ticket stream (the 12 seed tickets) + a compose
  box — type any issue and watch it resolve live.
- **Centre:** agent activity — Triage → Resolver → Reviewer, with the
  decision trace, token line and provenance chips for every answer.
  A reused fix pulses with a mint glow and lights its graph edges.
- **Right:** shared-memory panel (validated fixes with source ticket +
  human validator) and a metrics dashboard (reuse rate, tokens saved,
  time saved, with an animated tokens-with-Meko vs stuffing chart).
- **Review queue:** a draft (unvalidated) fix lands here with an
  editable textarea; Approve/Correct + Save writes it back to Meko
  and it appears in the memory panel.
- **"Run the 4-step demo"** button runs the whole loop in the UI.
- **Memory graph:** a real interactive SVG (not a text list) — hover
  or tap a node to light up its edges and see its relations in the
  detail box; fixes, tickets, agents and validators are colour-coded.
- **Mode toggle (Live / Offline):** every API response carries
  `"mode"`, and the badge shows it honestly — live only when
  `MEKO_MCP_URL` + `MEKO_API_KEY` are configured.

- **Left:** incoming ticket stream (the 12 seed tickets) + a compose
  box — type any issue and watch it resolve live.
- **Centre:** agent activity — Triage → Resolver → Reviewer, with the
  decision trace, token line and provenance chips for every answer.
- **Right:** shared-memory panel (validated fixes with source ticket +
  human validator) and a metrics dashboard (reuse rate, tokens saved,
  time saved, with a tokens-with-Meko vs stuffing chart).
- **Review queue:** a draft (unvalidated) fix lands here with an
  editable textarea; Approve/Correct + Save writes it back to Meko
  and it appears in the memory panel.
- **"Run the 4-step demo"** button runs the whole loop in the UI.
- **Mode toggle (Live / Offline):** every API response carries
  `"mode"`, and the badge shows it honestly — live only when
  `MEKO_MCP_URL` + `MEKO_API_KEY` are configured.

API: `GET /api/status`, `GET /api/memory`, `GET /api/tickets`,
`POST /api/resolve`, `POST /api/review`, `GET /api/metrics`,
`GET /api/graph`, `POST /api/run-demo` — all with `?live=1` for live
Meko. See `web/README.md` for the full endpoint list.

## New in v3 — memory graph, stale memory, what-if

See `docs/features.md` for the full write-up. In short:

- **Memory graph + timeline** (`src/features.py`): 16 nodes / 26
  edges, computed from real Triage searches — every edge cites a
  ticket ID. Shows how one fix propagates across agents and sessions,
  and when each fix was validated or learned.
- **Stale-memory detection** (`src/policies.py`): a policy registry
  tracks current policy versions. A fix whose source policy changed
  (e.g. returns policy v3.2 → v3.3: photo required before refund, the
  10% next-order offer removed) is flagged **stale** and is never
  silently reused — the Resolver drafts instead, and a human
  re-validation saves the updated fix and clears the flag. Run it with
  `python3 src/demo.py --features` (local) or `--live --features`.
  Verified: T-001 is the only stale fix; T-002/T-003/T-004 are current.
- **What-if comparison:** same issues with Meko vs without it —
  with Meko 3/3 reused, 270 tokens (est.), 15 min; without Meko 0/3,
  2,631 tokens, 54 min — **2,361 tokens (89.7% fewer) and 39 min
  saved**. Computed from real Resolver/Triage runs, not hand-written.
  Note: it runs after the demo has learned T-NEW-1, so all three
  issues are repeats by then.

Known honest gap the graph surfaced: the local keyword search
over-matches (it reuses T-001 for the missing-item issue T-010 and
T-002 for the tracking-link issue T-006); live semantic search does
not make those leaps. Documented in `docs/features.md`.

## Repo layout

```
README.md                  this file
ARCHITECTURE.md            design, Meko mapping, judging-criteria mapping
data/seed_tickets.json     12 synthetic tickets, 4 validated fixes (no real PII)
data/local_datapack.json   created on first run (local fallback state; git-ignored in spirit)
src/meko_client.py         Meko client: search_memory / save_memory / get_trace
src/agents.py              Triage / Resolver / Reviewer
src/demo.py                terminal demo — the 4-step loop + metrics
src/features.py            memory graph / timeline, stale detection, what-if
src/policies.py            policy-version registry for stale detection
src/app.py                 FastAPI backend for the web UI (see "Web UI")
src/seed_live.py           seed + verify the live Meko datapack
web/                       the UI: index.html + app.js + style.css (no build step)
tests/test_features.py     20 stdlib unittest tests for the v3 features
docs/demo_script.md        demo script for the submission video (UI-based)
docs/demo_walkthrough.html self-playing demo walkthrough (open in a browser)
docs/features.md           v3 features: graph, stale detection, what-if
```

## Live Meko

Live Meko is wired and verified (2026-12-05). The Meko account is
`chenhuiyu1997@gmail.com` (Free tier); the datapack is
`support_memory_datapack`
(`7b330793-05e8-431b-b762-805b3adca8eb`).

The client (`src/meko_client.py`) talks to Meko over its Streamable
HTTP MCP endpoint with a minimal stdlib JSON-RPC client — no Node/npx
at runtime. It uses the MCP tools `conversation_create`,
`memory_search`, `memory_add`, `memory_get_all`,
`memory_delete_by_id` and `datapack_describe`. No live response is
ever faked: if the endpoint is unreachable or returns an error, the
client raises with the HTTP status / error text.

Credentials live in `.env` in the repo root (never committed —
`.gitignore` includes `.env`, and the key appears in no other file):

```bash
MEKO_MCP_URL=https://mcp.mekodata.ai/mcp
MEKO_API_KEY=<your Meko API key>
MEKO_DATAPACK=support_memory_datapack
```

Seed the live datapack and verify it (idempotent — tickets already
present are skipped):

```bash
python3 src/seed_live.py
# Live datapack: support_memory_datapack — memory_count before seed: 1
# Seeded: added=3 skipped=1 live_total_ticket_ids=4
# Verify 'damaged mug refund': hit T-001 score=0.70 validated=True
```

Verified live demo (`python3 src/demo.py --live`, run twice with
identical output): step 1 reuses `T-001` (score 0.78), step 3 drafts
a new fix (best hit 0.29, below the live reuse threshold), step 4
reuses the learned `T-NEW-1` fix (score 0.67). Reuse 2/3 (67%);
tokens 198 sent vs 2,383 stuffing the full history (92% fewer,
estimated at 1 token ≈ 4 chars).

Two live-mode details worth knowing:

- **Reuse threshold is 0.50 live, 0.30 offline.** Live Meko scores
  are raw cosine similarity and are noisy — an unrelated promo query
  scored 0.30 against the refund fix, exactly at the old threshold.
  True matches score 0.67–0.78 live, so 0.50 separates them.
- **Stored text is structured** (`Ticket: / Issue: / Fix: / Source: /
  Validated by:`) with provenance in the memory metadata, so a live
  hit parses back into the same `MemoryRecord` the local store uses.

## Submission checklist

- [x] Repo scaffold + working offline demo
- [x] Seed data (12 synthetic tickets, 4 validated fixes)
- [x] Decision trace on every answer
- [x] Live Meko connection (MCP, verified — see "Live Meko" above)
- [x] Web UI (FastAPI + single-page frontend, verified by curl + live browser run)
- [x] Memory graph + stale-memory detection + what-if comparison (20/20 tests pass)
- [x] Demo walkthrough (`docs/demo_walkthrough.html`, self-playing; video recording script in `docs/demo_script.md`)
- [x] Demo video recorded — `docs/demo-video/support-memory-demo-v4.webm` (90 s, live Meko, captions baked in; re-record anytime with `python3 scripts/record_demo.py`); v3 video kept alongside
- [ ] Public GitHub repo with setup instructions (this README) — v4 commits are local only so far; push with `git push` once the remote is set (repo already exists at https://github.com/chenhuiyu/support-memory)
- [ ] Optional docs: architecture + token/relevance metrics (this repo)
- [ ] Submit on HackerEarth before Jan 17, 2027 11:59 PM PT

## Publishing to GitHub

The repo is git-initialised locally and committed (`.env` excluded —
check with `git status` / `git ls-files | grep -i env` before pushing;
the API key appears in no tracked file). GitHub is **not connected**
in this environment (the GitHub connector reports `not_connected`,
and `gh` is not logged in), so the push needs one human step first:
connect GitHub in Muse (Settings → Connectors → GitHub, sign in as
**chenhuiyu**), then:

```bash
cd contextcon-support-memory
git remote add origin https://github.com/chenhuiyu/support-memory.git
git push -u origin main
```

If `support-memory` is taken, use `contextcon-support-memory`
instead (`git remote set-url origin
https://github.com/chenhuiyu/contextcon-support-memory.git`).
Verify the repo loads at
https://github.com/chenhuiyu/support-memory before linking it from
the HackerEarth submission.
