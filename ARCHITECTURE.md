# Architecture — Support Memory

## System diagram (text)

```
Customer issue
     │
     ▼
 ┌────────┐   search_memory()   ┌──────────────────────────────┐
 │ Triage │ ──────────────────► │ Meko datapack                │
 └────────┘                     │ support_memory_datapack      │
     │                          │  • conversations (tickets)   │
     ▼                          │  • memory (validated fixes)  │
 ┌──────────┐  reuse / draft    │  • knowledge (policies/FAQs) │
 │ Resolver │ ─────────────────►│  • traces (decision traces)  │
 └──────────┘                   └──────────────────────────────┘
     │ draft (unvalidated)                ▲
     ▼                                    │ save_memory()
 ┌──────────┐                              │
 │ Reviewer │ ── human corrects ───────────┘
 │ (human)  │    only corrected fixes are saved
 └──────────┘
```

One datapack, one context layer. The three agents never keep private
memory — if a fix is worth using, it lives in Meko, where every agent
(and a human) can see it, reuse it, and audit it.

## Meko mapping

| Meko concept | How this project uses it |
|---|---|
| Datapack | `support_memory_datapack` — all context for this support desk in one governed, isolated environment. |
| `context_search` | `MekoClient.search_memory()` — Triage searches validated fixes before diagnosing. |
| `memory` | `MekoClient.save_memory()` — only human-corrected fixes are written back. Drafts are never saved. |
| Knowledge | Seed tickets carry `source` (policy version, FAQ, carrier SLA) — the fix cites it, so the answer is grounded, not invented. |
| Traces | `MekoClient.get_trace()` / `DecisionTrace` — for every answer: issue, action, memory hit + score, validator, tokens sent vs stuffed, and the step-by-step reasoning. This is the "why did the agent do that?" answer, in under 2 minutes. |
| MCP endpoint | One endpoint for the whole datapack (`https://mcp.mekodata.ai/mcp`); Claude / Cursor / Codex can all connect to the same memory. Live wiring is done — `src/meko_client.py` implements a minimal Streamable-HTTP MCP client (`conversation_create`, `memory_search`, `memory_add`, `memory_get_all`, `memory_delete_by_id`, `datapack_describe`); see README "Live Meko". |

## Data model

A memory record is one validated fix, with provenance:

```json
{
  "ticket_id": "T-001",
  "category": "refund_damaged_item",
  "customer_issue": "My parcel arrived damaged …",
  "fix": "Apologise, ask for a photo …",
  "source": "ticket T-001 + returns policy v3.2",
  "validated_by": "human reviewer: A. Tan (support lead)",
  "validated_fix": true,
  "resolution_time_minutes": 4
}
```

The local fallback store (`data/local_datapack.json`) uses exactly this
schema, so swapping it for live Meko changes the transport, not the
data.

## Why the human-in-the-loop matters

An agent that writes its own guesses into shared memory poisons every
other agent. The rule here is strict:

- **Validated fix** → reusable, citable, shown with its validator.
- **Draft** → labelled unvalidated, shown to a human, never saved.
- **Human correction** → the only thing written to Meko.

That is also what makes the demo's step 3 → 4 transition meaningful:
the system demonstrably *learns* once, and the learning is audited.

## Token efficiency (measured in the demo)

For each answer the demo counts tokens (approx. 1 token ≈ 4 chars) for:

- **With Meko:** only the retrieved fix (or draft) is sent.
- **Stuffing:** the full history of all 12 tickets, every turn.

The demo run reports the saving (see `src/demo.py` output). The
numbers are computed from the actual seed data in the run — not
hard-coded.

## Judging-criteria mapping

| Criterion (weight) | Where it shows up |
|---|---|
| Use of Meko — 30% | One shared datapack; search-before-diagnose; validated-only reuse; traces on every answer. |
| Impact & usefulness — 25% | Real support pain: repeat issues re-diagnosed daily. Resolution time ~18 min → ~5 min per reused issue (seed data). |
| Technical execution — 20% | Working demo offline and live against Meko, typed Python, no paid APIs, clean agent separation. |
| Innovation — 15% | Memory as a governed, human-validated asset — agents learn from each other, with an audit trail, instead of each keeping private history. |
| Presentation — 10% | 3-minute demo script in `docs/demo_script.md`; the terminal output is the storyboard. |

## Web UI (v3)

`src/app.py` (FastAPI) serves `web/` and a JSON API over the same
agents as the terminal demo — no second implementation of the logic.
Every response carries `"mode": "live" | "local-fallback"`, and live
is only used when `MEKO_MCP_URL` + `MEKO_API_KEY` are configured.
`GET /api/graph` uses `src/features.py` (real Triage-computed reuse);
`POST /api/run-demo` runs the 4-step loop server-side and returns
every step + metrics, so the UI's demo button shows exactly what the
terminal demo prints. `POST /api/review` writes a human-corrected fix
back through the Reviewer — the same code path as the terminal demo's
step 3b.

## New in v3 — graph, stale memory, what-if

- **Memory graph / timeline** (`src/features.py`): nodes are fixes,
  tickets, validators and agents; edges are computed from real Triage
  searches and carry evidence (ticket IDs). 16 nodes / 26 edges after
  the demo learns T-NEW-1.
- **Stale-memory detection** (`src/policies.py`): the registry maps
  each source policy to its current version. `check_stale()` flags
  fixes citing a superseded version; `Resolver(enforce_freshness=True)`
  drops stale hits before the reuse decision and records the skip in
  the trace; `revalidate_fix()` saves the corrected fix and clears
  the flag. See `docs/features.md`.
- **What-if** (`compare_with_without_meko`): runs the same issues
  twice — once through the real agents with Meko, once with memory
  disabled — and reports both sides.

## What is deliberately not in this build

- No LLM call. The Resolver's draft is rule-based, so the memory loop
  runs offline. Swapping `Resolver.draft_fix()` for an LLM call is a
  one-function change — the interface is one string in, one string out.
- No real customer data. All 12 tickets are synthetic; names and order
  numbers are invented.
