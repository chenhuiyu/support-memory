# Creative features — Support Memory

Two features added on top of the core loop, both implemented for real
(no mock text): a **memory graph / timeline** and **stale-memory
detection with human re-validation**, plus a **with-vs-without-Meko**
comparison that runs the real agents. All three are shown by
`python3 src/demo.py --features` (local or `--live`).

```bash
python3 src/demo.py              # default loop, unchanged
python3 src/demo.py --features   # + stale check, re-validation, graph, timeline, what-if
python3 src/demo.py --live --features   # same, against live Meko
```

Code: `src/features.py` (graph, timeline, stale check, re-validation,
what-if), `src/policies.py` (policy registry + parsing),
`src/agents.py` (one opt-in hook in `Resolver`), `src/demo.py`
(`--features` flag only). Tests: `tests/test_features.py`.

## 1. Memory graph / timeline — `build_memory_graph(client)`, `build_timeline(client)`

**What it does.** Turns the shared memory into an inspectable graph
and a dated timeline, so anyone can see what the agents actually know,
where each fix came from, and what gets reused.

- **Nodes:** every validated fix (`fix:T-001` …), its source ticket,
  its validator (person — A. Tan, M. Lee, Y. Chen), and the agents
  that used it (Triage / Resolver / Reviewer).
- **Edges** (every edge carries `evidence` — a ticket ID or the list of
  issues that triggered it; no invented edges):
  - fix `solves` ticket — the ticket the fix came from;
  - fix `learned from` ticket — T-NEW-1 was learned from the T-005 draft;
  - fix `validated by` person — the human validator in the record;
  - fix `reviewed by` Reviewer — the human-review step behind the validation;
  - fix `found by` Triage / `reused by` Resolver — only when a real
    search reused the fix (see below);
  - fix `saved by` Reviewer — human-corrected fixes written back to Meko.
- **Reuse counts are computed, not asserted:** `build_memory_graph`
  runs Triage search over the 12 seed issues + the 2 demo repeat
  issues (damaged mug, WELCOME10 repeat) and counts a fix as reused
  for an issue when it is the best hit at or above the client's reuse
  threshold. Stale fixes are excluded when freshness is enforced,
  exactly as the Resolver does.
- **Timeline:** one `validated` event per fix, dated from the seed
  data (`validated_at`), plus a `learned` event for fixes learned in a
  demo run (T-NEW-1), dated with the demo run date (Asia/Singapore).

**Measured (2026-12-05 runs, after the demo learned T-NEW-1):**

| | local fallback | live Meko |
|---|---|---|
| Nodes | 16 (5 fixes, 5 tickets, 3 people, 3 agents) | 16 (same) |
| Edges | 26 | 26 |
| Reuses (14 issues searched) | 10 | 8 |

Reuse detail (local): T-001 ← T-001, T-010, demo; T-002 ← T-002, T-006;
T-003 ← T-003, T-009; T-004 ← T-004; T-NEW-1 ← T-005, demo.
Live, the semantic search is stricter: T-002 ← T-002 only and
T-001 ← T-001, demo (8 reuses total).

**Honest observation the graph surfaced:** the local keyword search
over-matches — it reuses the damaged-refund fix T-001 for the
missing-item issue T-010 ("parcel"/"item" overlap), the delivery-delay
fix T-002 for the tracking-link issue T-006, and the payment-failed fix
T-003 for the duplicate-charge issue T-009. Live Meko's semantic
search does not make the T-001/T-010 or T-002/T-006 leaps (it does
still match T-003 for T-009). The graph reports these as the search
actually behaves rather than hiding them — they are a real argument
for a relevance threshold, not a bug in the graph.

Timeline (same in both modes):

```
2026-11-03 [validated] T-001 (A. Tan, returns policy v3.2 — later re-validated to v3.3)
2026-11-06 [validated] T-002 (A. Tan, carrier SLA)
2026-11-09 [validated] T-003 (M. Lee, payments FAQ)
2026-11-11 [validated] T-004 (A. Tan, exchange policy v2.1)
2026-12-05 [learned]   T-NEW-1 (Y. Chen, human correction in the demo run)
```

## 2. Stale-memory detection — `src/policies.py` + `check_stale(client)`

**The problem.** A validated fix is only as good as the policy it was
validated against. Policies change; a fix that cites the old version
must not be silently reused.

**Policy registry** (`POLICY_REGISTRY` in `src/policies.py`) — the
single source of truth for current versions:

| Policy | Current | Notes |
|---|---|---|
| returns policy | **v3.3** (changed 2026-12-01, supersedes v3.2) | Damaged-item refunds now require a photo of the damage **before** the refund is issued; the 10% off the next order offer was removed. |
| exchange policy | v2.1 | current |
| payments FAQ | v1.4 | current |
| promo terms | v2.0 | current — WELCOME10 needs a $50 minimum spend, excludes sale items |
| carrier SLA | (unversioned) | cited by T-002; unversioned sources can never go stale |

**How it works.**

1. `parse_policy_source(source)` parses a fix's `source` field, e.g.
   `"ticket T-001 + returns policy v3.2"` → `("returns policy", "3.2")`.
   Sources with no known policy, or an unversioned one (carrier SLA,
   payments FAQ), are never flagged.
2. `check_stale(client)` compares every validated fix against the
   registry and returns `{"stale": [...], "ok": [...], "checked": n,
   "stale_count": n}`. Each stale entry carries `ticket_id`, `fix`,
   `old_version`, `current_version`, `what_changed`, `changed_on`,
   and `status: "stale — needs re-validation"`.
3. `filter_stale(hits)` splits memory hits into `(usable, stale)`.
   A stale hit is never in the usable list, and gets a `stale`
   attribute saying why it was skipped.

**How it changes the resolve path.** `Resolver` takes an opt-in
`enforce_freshness=True` (default `False`, so the plain demo is
byte-for-byte unchanged). When on, it drops stale hits before the
reuse decision and the decision trace records the skip:

```
Stale fix T-001 was NOT reused: its source returns policy v3.2 is
behind the current v3.3 — drafting instead, needs human re-validation.
```

The demo's `--features` mode then runs the human step:
`revalidate_fix(client, "T-001", corrected_fix, validator)` saves the
corrected fix with the source bumped to the current version
(`returns policy v3.3`), which clears the stale flag — `check_stale`
afterwards reports 0 stale. In live mode the old record is deleted
first, so the datapack holds exactly one version of the fix. The
corrected fix reflects v3.3: photo **before** the refund, no 10%
offer. The same damaged-mug issue is then resolved again and reuses
the updated T-001.

**Measured:** on the clean seed, `check_stale` flags exactly one fix —
T-001 (returns policy v3.2 → v3.3) — and not T-002, T-003, or T-004.

## 3. What-if comparison — `compare_with_without_meko(client, issues)`

Resolves the same issues twice with the real Triage + Resolver:

- **With Meko:** reuse, tokens sent, and time from real searches
  (reused fix ~5 min, new issue ~18 min — the seed-data baselines).
- **Without Meko:** every issue diagnosed from scratch — reuse 0%,
  tokens = stuffing the full history every turn, time = 18 min each.
  Token counts are estimated (1 token ≈ 4 chars) and labelled as such.

**Measured (2026-12-05, 3 demo issues; local and live identical —
token counts are computed from the same record texts):**

| | with Meko | without Meko |
|---|---|---|
| Reused | 3/3 (100%) | 0/3 (0%) |
| Tokens sent (est.) | 270 | 2,631 |
| Time | 15 min | 54 min |
| **Savings** | **2,361 tokens (89.7% fewer), 39 min** | |

Note the framing: the comparison runs at the end of the demo, after
T-NEW-1 has been learned, so by then all three demo issues are repeats
(the step-3 promo issue was new when it first arrived, and is a repeat
after the human correction is saved). With freshness enforced the
damaged-mug issue counts as new until its re-validation, so the
with-Meko column is 1/2 reused on `[damaged, promo-repeat]` — the
comparison stays honest about stale memory.

## Demo outputs

**Default demo — unchanged** (local and live, 2026-12-05):
reuse 2/3 (67%); tokens 198 sent vs 2,383 stuffing the full history
(92% fewer). Live: step 1 reuses T-001 (score 0.74–0.78), step 3
drafts, step 4 reuses T-NEW-1.

**`--features` demo** (local and live, 2026-12-05):
stale check flags T-001; step 1 drafts instead of reusing; step 1b
re-validates T-001 to v3.3 and the same issue then reuses it;
steps 3–4 unchanged; metrics reuse 2/4 (50%) over the four
resolutions, tokens 244 sent vs 3,211 stuffed (92% fewer); then the
graph, timeline, and what-if sections above.

## Live-mode housekeeping

`--features` in live mode replaces the T-001 record (old v3.2 deleted,
new v3.3 saved) and saves T-NEW-1. After verification the live
datapack was restored to its clean seed state: 4 memories
(T-001…T-004), T-001 back on returns policy v3.2, verified with
`src/seed_live.py` (added=0, skipped=4, memory_count=4).

## Tests

`python3 -m unittest discover -s tests -v` — 20 tests, all passing.
They cover: graph nodes/edges cite real ticket IDs; stale detection
flags T-001 only; a stale fix is not reused with freshness enforced
(and is reused without it); re-validation clears the stale flag and
makes the fix reusable again; the what-if shows 0% reuse without
Meko and positive token/time savings with it; and the two demo modes
as subprocesses (default demo unchanged, `--features` demo takes the
stale path).

## Remaining gaps / next steps

- **Policy registry is hand-maintained.** The v3.3 change is entered
  by a human in `src/policies.py`. A real deployment would pull
  current versions from the policy source itself (or a webhook) instead
  of a code edit.
- **Local keyword search over-matches** (see the graph observation
  above). Worth a relevance threshold or a "confirm before reusing a
  cross-category hit" step; live semantic search is already stricter.
- **No scheduled re-check.** `check_stale` runs on demand (demo /
  function call). A daily cron that flags newly stale fixes to a
  support lead would close the loop.
- **Re-validation is one fix at a time.** If a policy change stales
  many fixes at once, the human flow needs a batch queue, not a
  per-issue prompt.
