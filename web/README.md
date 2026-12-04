# Support Memory — web UI

Dark, single-page UI for the Support Memory hackathon project
(ContextCon Theme 02: "Never Solve It Twice"). Three agents — Triage,
Resolver, Reviewer — share one Meko datapack, so a solved issue is
never solved twice. No build step, no CDN: `index.html` + `app.js` +
`style.css` only, served by the FastAPI backend in `src/app.py`.

## Run

```bash
# 1. Install deps (once). Either:
pip install --user -r requirements.txt        # system python
# or use the repo venv (already created):
~/workspace/contextcon-support-memory/.venv/bin/pip install -r requirements.txt

# 2. Start (one command, from the repo root):
python3 src/app.py
# -> http://127.0.0.1:8000
```

`python3 src/app.py` works with the system python too: if `fastapi`
is not importable it re-execs under `.venv/bin/python` when the venv
exists.

## Modes — live Meko vs local fallback

- **Default: local fallback.** Fully offline, no keys needed. The
  store mirrors the Meko datapack schema, seeded from
  `data/seed_tickets.json` (12 tickets, 4 validated fixes).
- **Live Meko:** toggle **Live Meko** in the header, or pass
  `?live=1` on any API call, or set `SUPPORT_MEMORY_LIVE=1`.
  Live needs `MEKO_MCP_URL` / `MEKO_API_KEY` / `MEKO_DATAPACK` in
  the environment or the repo `.env`. If live is requested but not
  configured, the API answers in local fallback and says so
  (`"live_error"` in the response, amber badge in the UI) — it never
  silently claims live. Every API response includes
  `"mode": "live" | "local-fallback"`.

The mode badge in the header always shows the **actual** mode from
the last API response, never the requested one.

## Endpoints (all JSON)

| Endpoint | What it does |
|---|---|
| `GET /` | This UI. |
| `GET /api/status?live=1` | mode, datapack, validated fix count, total records, live datapack `memory_count` when live. |
| `GET /api/memory?live=1` | All validated fixes with provenance: `ticket_id`, `category`, `issue`, `fix`, `source`, `validated_by`. Live mode reads the live datapack directly. |
| `GET /api/tickets` | The 12 seed tickets. |
| `POST /api/resolve` `{issue, channel}` | Runs Triage + Resolver. Returns `answer`, `action` (`reuse_validated_fix` / `draft_new_fix`), `hit` (`ticket_id` / `score` / `source` / `validated_by`), decision-trace steps, `tokens_sent` vs `tokens_if_stuffed` (estimated, 1 token ≈ 4 chars), `elapsed_seconds`. |
| `POST /api/review` `{issue, draft, corrected_fix, category, validator}` | Human-in-the-loop: saves the corrected fix via Reviewer to Meko / the local store as `T-NEW-1`, returns the saved record. In live mode a previous `T-NEW-1` is deleted first so the datapack holds one version. |
| `GET /api/metrics` | Reuse rate, tokens sent vs stuffed, time saved, counts — computed from a built-in 3-issue demo run in a throwaway in-memory store (read-only; never mutates the real datapack). Token counts are estimated. |
| `GET /api/graph` | Memory graph + timeline, from `src/features.py` when available (`build_memory_graph` / `build_timeline`: reuse computed from real Triage searches, every edge carries evidence), with a built-in fallback if that module is missing. In live mode the graph runs 14 live searches, so it takes ~15–20 s. |
| `POST /api/run-demo` | Runs the full 4-step loop (repeat → reuse → new issue + human correction → same issue again) and returns every step + metrics. Local mode resets the local store to the clean seed first; live mode resets the learned `T-NEW-1` fix and re-seeds, like `python3 src/demo.py --live`. |

Verified numbers (local fallback, clean seed): reuse **2/3 (67%)**,
tokens **198 sent vs 2,383 stuffing the full history (92% fewer)**,
~26 min saved per demo loop (seed baselines: new issue ~18 min,
reused fix ~5 min).

## What each panel shows

- **Incoming tickets (left):** the 12 seed tickets — validated ones
  marked ✓, drafts marked "draft only". Click one to resolve it, or
  type a new issue in the compose box (with channel selector). The
  three quick chips resolve the demo issues in one click.
- **Agent activity (centre):** the decision trace for the last
  resolution, step by step: Triage (searched Meko first, what it
  found), Resolver (reused fix with provenance chips, or a draft),
  plus the token line (sent vs stuffed). The **Run the 4-step demo**
  button animates all four demo steps here in sequence.
- **Shared memory (right):** every validated fix in the datapack,
  with its source ticket and human validator — the memory all three
  agents share.
- **Metrics (right):** reuse rate, tokens saved, time saved, fix
  counts, and a bar chart comparing tokens with Meko vs stuffing the
  full history.
- **Human review queue:** when a resolve returns a draft (no
  validated fix exists), it lands here with an editable textarea.
  **Approve & save to Meko** writes the corrected fix back as a
  validated fix; it then appears in the shared-memory panel, and the
  next identical issue is reused instantly.
- **Memory graph & timeline:** how fixes, tickets, validators and
  agents connect (edges carry evidence), and when each fix was
  validated or learned.

## Notes

- The local store lives in `data/local_datapack.json` (gitignored).
  It is the mirror of the datapack: resolving a new issue and saving
  its correction adds `T-NEW-1` to it. **Run demo** resets it to the
  clean seed first, so step 3 is genuinely new every time. Deleting
  the file restores the clean seed on next start.
- In live mode, reads never overwrite the local store; the graph
  endpoint swaps live records into the client's in-memory store for
  that request only.
- Token counts are estimates (1 token ≈ 4 chars) and are labelled as
  such in the UI and the API. Resolution times are seed-data
  baselines, not live measurements.
