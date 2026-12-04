"""Terminal demo for Support Memory — ContextCon Theme 02.

Runs the 4-step loop end-to-end:

  1. Repeat issue   — damaged-item refund: Triage finds validated fix T-001.
  2. Reuse          — Resolver reuses it, cites the source ticket.
  3. New issue      — promo code not applying: no validated fix, Resolver
                      drafts, a human corrects it, the correction is saved
                      to Meko.
  4. Same issue again — solved instantly from memory (the fix saved in 3).

Run:
  python3 src/demo.py            # local fallback, offline, no keys
  python3 src/demo.py --live     # live Meko (needs .env; see README)

In --live mode the demo first resets the live demo state (deletes the
learned T-NEW-1 fix, if any) and ensures the 4 validated seed fixes
are in the live datapack, so step 3 is genuinely new on every run.
If --live is requested but no Meko credentials are configured, the
demo refuses to run in fallback and exits — it never claims a live
run it did not do.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Allow running as `python3 demo.py` from src/ and `python3 src/demo.py`
# from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents import BASELINE_NEW_MINUTES, BASELINE_REUSE_MINUTES, Resolver, Reviewer, Triage  # noqa: E402
from meko_client import MekoClient  # noqa: E402


def banner(title: str) -> None:
    print(f"\n{'=' * 68}\n{title}\n{'=' * 68}")


def show_hits(hits, threshold: float = 0.30) -> None:
    if not hits:
        print("Triage searched Meko first: no candidate fixes found")
    else:
        best = hits[0]
        print(f"Triage searched Meko first: {len(hits)} candidate(s), "
              f"best {best.record.ticket_id} score {best.score:.2f} "
              f"(reuse needs >= {threshold:.2f})")


def show_trace(res) -> None:
    t = res.trace
    print(f"  action:        {t.action}")
    if t.memory_hit:
        h = t.memory_hit
        print(f"  memory hit:    {h.record.ticket_id} (score {h.score:.2f})")
        print(f"  source:        {h.record.source}")
        print(f"  validated by:  {h.record.validated_by}")
    else:
        print("  memory hit:    none")
    print(f"  tokens sent:   {t.tokens_sent} (vs {t.tokens_if_stuffed} if full history stuffed)")
    saved = t.tokens_if_stuffed - t.tokens_sent
    pct = 100 * saved / max(1, t.tokens_if_stuffed)
    print(f"  token saving:  {saved} tokens, {pct:.0f}% fewer than stuffing")
    print("  decision trace:")
    for step in t.steps:
        print(f"    - {step}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Support Memory demo")
    parser.add_argument("--live", action="store_true",
                        help="run against live Meko (needs .env)")
    parser.add_argument("--features", action="store_true",
                        help="also run the creative features: stale-memory "
                        "detection + re-validation, memory graph / timeline, "
                        "and the with-vs-without-Meko comparison "
                        "(see docs/features.md)")
    args = parser.parse_args()

    # Deterministic demo: always start from the clean seed, so step 3 is
    # genuinely a new issue on every run. The learned fix lives only for
    # this run (saved to data/local_datapack.json, then reset next run).
    state = Path(__file__).resolve().parent.parent / "data" / "local_datapack.json"
    if state.exists():
        state.unlink()
    meko = MekoClient(live=args.live)
    if args.live and meko.mode != "live":
        print("ERROR: --live requested but Meko is not configured "
              "(MEKO_MCP_URL / MEKO_API_KEY missing from env / .env).")
        print("Refusing to run in local fallback and call it live.")
        return 2
    if meko.mode == "live":
        deleted = meko.reset_live_demo_state()
        seeded = meko.ensure_live_seed()
        status = meko.live_datapack_status()
        print(f"Live datapack verified: {status.get('datapack_name')} "
              f"({status.get('datapack_id')}) — "
              f"memory_count={status.get('memory_count')}")
        print(f"Live demo reset: deleted {deleted} learned fix(es) "
              f"(T-NEW-1); seed: added={seeded['added']} "
              f"skipped={seeded['skipped']} live_total={seeded['live_total']}")
    triage, reviewer = Triage(meko), Reviewer(meko)
    # --features only: the Resolver refuses to reuse a fix whose source
    # policy has moved on (see features.py / policies.py). Default off,
    # so the plain demo loop is unchanged.
    resolver = Resolver(meko, enforce_freshness=args.features)

    # --features only: stale-memory check, before any issue is resolved.
    stale_report = None
    if args.features:
        from features import check_stale  # noqa: E402
        stale_report = check_stale(meko)
        banner("Features — Stale-memory check (policy registry)")
        print(f"Checked {stale_report['checked']} validated fixes: "
              f"{stale_report['stale_count']} stale, "
              f"{len(stale_report['ok'])} current.")
        for s in stale_report["stale"]:
            print(f"  STALE {s['ticket_id']}: {s['policy']} v{s['old_version']} "
                  f"-> current v{s['current_version']} "
                  f"(changed {s['changed_on']})")
            print(f"    {s['what_changed']}")
            print(f"    status: {s['status']}")
        for ok_id in stale_report["ok"]:
            print(f"  current: {ok_id}")

    banner("Support Memory — ContextCon Theme 02: Never Solve It Twice")
    print(f"Meko mode: {meko.mode}")
    if meko.mode == "local-fallback":
        print("  (No MEKO_MCP_URL / MEKO_API_KEY set, so this run uses the")
        print("   local fallback store mirroring the Meko datapack schema.")
        print("   No live Meko response is shown or claimed.)")
    else:
        print(f"  (Live Meko MCP: {meko.mcp_url} — datapack {meko.datapack} "
              f"({meko.datapack_id}))")
    print(f"Datapack: {meko.datapack} — {meko.total_records()} tickets, "
          f"{meko.validated_fix_count()} validated fixes")

    results = []

    # --- Step 1 + 2: repeat issue, reused --------------------------------
    banner("Step 1-2 — Repeat issue arrives, fix reused (damaged item, refund)")
    issue1 = "My parcel arrived damaged, the mug is cracked. I want a refund."
    print(f"Customer: {issue1}")
    hits = triage.triage(issue1)
    show_hits(hits, meko.reuse_threshold)
    res1 = resolver.resolve(issue1, hits)
    print(f"Resolver: {res1.answer}")
    show_trace(res1)
    results.append(res1)

    # --features only: T-001 was flagged stale above, so the Resolver
    # drafted instead of reusing it. A human re-validates the fix
    # against returns policy v3.3, then the same issue reuses the
    # updated fix.
    if args.features:
        from features import revalidate_fix  # noqa: E402
        banner("Step 1b — Human re-validates the stale fix (returns policy v3.3)")
        corrected_t001 = (
            "Apologise, ask for a photo of the damage BEFORE issuing any "
            "refund, then issue a full refund to the original payment "
            "method within 3-5 business days and offer a free "
            "replacement. No return of the damaged item is required. "
            "(Re-validated under returns policy v3.3 — the 10% next-order "
            "offer was removed.)"
        )
        print(f"Human correction: {corrected_t001}")
        updated = revalidate_fix(
            meko, "T-001", corrected_t001,
            "human reviewer: A. Tan (support lead)")
        print(f"Saved to Meko datapack: {updated.ticket_id} "
              f"(source now: {updated.source}; validated_by="
              f"{updated.validated_by})")
        from features import check_stale as _check_stale  # noqa: E402
        after = _check_stale(meko)
        print(f"Stale check after re-validation: {after['stale_count']} stale "
              f"fix(es) left (T-001 cleared).")
        print(f"Customer (same issue again): {issue1}")
        hits1b = triage.triage(issue1)
        show_hits(hits1b, meko.reuse_threshold)
        res1b = resolver.resolve(issue1, hits1b)
        print(f"Resolver: {res1b.answer}")
        show_trace(res1b)
        results.append(res1b)

    # --- Step 3: new issue, draft, human corrects, save ------------------
    banner("Step 3 — New issue arrives (promo code not applying)")
    issue2 = "My promo code WELCOME10 says invalid at checkout, but it is still in date."
    print(f"Customer: {issue2}")
    hits2 = triage.triage(issue2)
    show_hits(hits2, meko.reuse_threshold)
    res2 = resolver.resolve(issue2, hits2)
    print(f"Resolver draft: {res2.answer}")
    show_trace(res2)
    results.append(res2)

    banner("Step 3b — Human reviewer corrects the draft, fix saved to Meko")
    corrected = (
        "WELCOME10 needs a minimum spend of $50 and excludes sale items — "
        "that is why it shows invalid, not because it expired. Check the "
        "cart total and excluded categories first, then either apply the "
        "code once the cart qualifies or offer an equivalent 10% code that "
        "covers sale items."
    )
    print(f"Human correction: {corrected}")
    record = reviewer.review(issue2, res2.answer, corrected_fix=corrected,
                             category="promo_code_not_applying")
    print(f"Saved to Meko datapack: {record.ticket_id} "
          f"(validated_fix=True, validated_by={record.validated_by})")
    print(f"Validated fixes now: {meko.validated_fix_count()} "
          f"(was {meko.validated_fix_count() - 1})")

    # --- Step 4: same issue again, instant from memory -------------------
    banner("Step 4 — Same issue arrives a third time")
    issue3 = "WELCOME10 is not working for me at checkout, it says invalid."
    print(f"Customer: {issue3}")
    hits3 = triage.triage(issue3)
    show_hits(hits3, meko.reuse_threshold)
    res3 = resolver.resolve(issue3, hits3)
    print(f"Resolver: {res3.answer}")
    show_trace(res3)
    results.append(res3)

    # --- Metrics ----------------------------------------------------------
    banner(f"Metrics — measured in this run ({meko.mode})")
    reused = sum(1 for r in results if r.reused)
    print(f"Reuse rate:              {reused}/{len(results)} issues "
          f"({100 * reused / len(results):.0f}%) solved from memory")
    print(f"Validated fixes:         {meko.validated_fix_count()} "
          f"(seeded 4, +1 learned in this demo)")
    print("Resolution time (seed data, not live timing):")
    print(f"  re-diagnosing a new issue: ~{BASELINE_NEW_MINUTES} min")
    print(f"  reusing a validated fix:   ~{BASELINE_REUSE_MINUTES} min")
    print(f"  saving per reused issue:   ~{BASELINE_NEW_MINUTES - BASELINE_REUSE_MINUTES} min")
    total_sent = sum(r.trace.tokens_sent for r in results)
    total_stuffed = sum(r.trace.tokens_if_stuffed for r in results)
    print("Tokens (approx, 1 token ≈ 4 chars):")
    print(f"  with Meko (retrieved slice only): {total_sent}")
    print(f"  stuffing all {meko.total_records()} tickets every turn: {total_stuffed}")
    print(f"  saving: {total_stuffed - total_sent} tokens "
          f"({100 * (total_stuffed - total_sent) / max(1, total_stuffed):.0f}% fewer)")
    print(f"Demo wall time per step: "
          + ", ".join(f"{r.elapsed_seconds * 1000:.2f} ms" for r in results))

    # --features only: memory graph, timeline, what-if comparison.
    if args.features:
        from features import (build_memory_graph, build_timeline,  # noqa: E402
                              compare_with_without_meko)
        banner("Features — Memory graph")
        graph = build_memory_graph(meko, enforce_freshness=True)
        c = graph["counts"]
        print(f"Graph: {c['nodes']} nodes "
              f"({c['fixes']} fixes, {c['tickets']} tickets, "
              f"{c['people']} people, {c['agents']} agents), "
              f"{c['edges']} edges, {c['total_reuses']} reuses "
              f"(Triage search over 12 seed + 2 demo issues).")
        for edge in graph["edges"]:
            print(f"  {edge['from']} --{edge['label']}--> {edge['to']} "
                  f"[evidence: {edge['evidence']}]")
        banner("Features — Timeline")
        for ev in build_timeline(meko):
            print(f"  {ev['date']} [{ev['type']}] {ev['ticket_id']}: "
                  f"{ev['summary']}")
        banner("Features — What-if: same issues, with Meko vs without it")
        whatif = compare_with_without_meko(
            meko, [issue1, issue2, issue3], enforce_freshness=True)
        w, wo, s = (whatif["with_meko"], whatif["without_meko"],
                    whatif["savings"])
        print(f"  with Meko:    {w['reused']}/{whatif['issues']} reused "
              f"({100 * w['reuse_rate']:.0f}%), {w['tokens_sent_total']} "
              f"tokens sent (est.), {w['time_minutes_total']} min")
        print(f"  without Meko: {wo['reused']}/{whatif['issues']} reused "
              f"({100 * wo['reuse_rate']:.0f}%), {wo['tokens_sent_total']} "
              f"tokens sent (est.), {wo['time_minutes_total']} min")
        print(f"  savings:      {s['tokens_saved']} tokens "
              f"({s['tokens_saved_pct']}% fewer), "
              f"{s['minutes_saved']} min")
        print(f"  ({whatif['notes']})")

    print("\nDemo complete. Nothing was submitted, no external account used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
