"""Creative features for Support Memory (ContextCon Theme 02).

1. Memory graph / timeline — what the shared memory actually contains,
   who validated it, and which fixes get reused, computed from real
   searches, not hand-drawn.
2. Stale-memory detection — a fix whose source policy has moved on is
   flagged, never silently reused, and re-validated by a human.
3. What-if comparison — the same issues resolved with Meko vs without
   it, using the real Triage / Resolver, not hand-written numbers.

Everything here returns plain dicts / lists (JSON-serialisable) and
works in both modes: the local fallback store and live Meko. The local
store is Meko's in-process mirror (see meko_client.py), so in live
mode the graph / stale check read the mirror that save_memory keeps
in sync with the live datapack.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    _SINGAPORE_TZ = ZoneInfo("Asia/Singapore")
except Exception:  # pragma: no cover - tzdata missing
    _SINGAPORE_TZ = timezone(timedelta(hours=8))

from agents import BASELINE_NEW_MINUTES, BASELINE_REUSE_MINUTES, Resolver, Triage
from meko_client import MekoClient, MemoryRecord
from policies import bump_source_to_current, filter_stale, is_stale  # noqa: F401

# The two repeat issues from the demo loop (demo.py, steps 1-2 and 4).
# These are the issues that *can* be solved from memory; the new promo
# issue in step 3 is deliberately not one of them.
DEMO_REPEAT_ISSUES = [
    "My parcel arrived damaged, the mug is cracked. I want a refund.",
    "WELCOME10 is not working for me at checkout, it says invalid.",
]

AGENTS = ("Triage", "Resolver", "Reviewer")

_TICKET_RE = re.compile(r"\bticket\s+(T-NEW-\d+|T-\d+)\b", re.IGNORECASE)
_VALIDATOR_RE = re.compile(r"human reviewer:\s*([^()]+?)\s*(?:\(|$)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def validated_fixes(client: MekoClient) -> list[MemoryRecord]:
    """Validated fixes in the store (local mirror, kept in sync live)."""
    return [r for r in client._local.records if r.validated_fix]


def _validator_name(validated_by: str | None) -> str | None:
    if not validated_by:
        return None
    m = _VALIDATOR_RE.search(validated_by)
    if m:
        return m.group(1).strip()
    return validated_by.replace("human reviewer:", "").strip() or None


def _seed_tickets(client: MekoClient) -> list[dict]:
    data = json.loads(Path(client.seed_path).read_text())
    return data["tickets"]


# ---------------------------------------------------------------------------
# Feature 1 — memory graph / timeline
# ---------------------------------------------------------------------------

def _compute_reuse(client: MekoClient, *, enforce_freshness: bool = False
                   ) -> dict[str, list[dict]]:
    """Which fixes actually get reused, computed by running Triage.

    Runs Triage search over the 12 seed issues + the 2 demo repeat
    issues. A fix counts as reused for an issue when it is the best
    hit at or above the client's reuse threshold (stale fixes excluded
    when enforce_freshness is on, exactly as the Resolver does).
    Returns {ticket_id: [{issue, cited_by}, ...]}.
    """
    triage = Triage(client)
    reuse: dict[str, list[dict]] = {}
    issues: list[tuple[str, str]] = [
        (t["ticket_id"], t["customer_issue"]) for t in _seed_tickets(client)
    ]
    issues += [("demo", issue) for issue in DEMO_REPEAT_ISSUES]
    for cited_by, issue in issues:
        hits = triage.triage(issue)
        if enforce_freshness:
            hits, _ = filter_stale(hits)
        if not hits:
            continue
        best = hits[0]
        if best.score < client.reuse_threshold:
            continue
        reuse.setdefault(best.record.ticket_id, []).append(
            {"issue": issue, "cited_by": cited_by, "score": round(best.score, 2)}
        )
    return reuse


def build_memory_graph(client: MekoClient, *, enforce_freshness: bool = False
                       ) -> dict:
    """Memory graph: fixes, their source tickets, validators, agents.

    Nodes: every validated fix, its source ticket, its validator
    (person), and the agents that used it (Triage / Resolver /
    Reviewer). Edges, each with evidence citing a ticket ID or a
    search result — no invented edges:
      fix "solves" ticket        — the ticket the fix came from
      fix "learned from" ticket  — T-NEW-1: learned from the T-005 draft
      fix "validated by" person  — the human validator in the record
      fix "reviewed by" Reviewer — the human-review step behind the
                                   validation (evidence: validated_by)
      fix "found by" Triage      — Triage search returned it as best hit
      fix "reused by" Resolver   — Resolver reused it (score >= threshold)
      fix "saved by" Reviewer    — human-corrected fixes the Reviewer
                                   wrote back to Meko (T-NEW-1)
    """
    fixes = validated_fixes(client)
    reuse = _compute_reuse(client, enforce_freshness=enforce_freshness)

    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def add_node(node_id: str, node: dict) -> None:
        nodes.setdefault(node_id, node)

    for fix in fixes:
        fix_id = f"fix:{fix.ticket_id}"
        uses = reuse.get(fix.ticket_id, [])
        add_node(fix_id, {
            "id": fix_id, "type": "fix", "ticket_id": fix.ticket_id,
            "label": f"Validated fix {fix.ticket_id} ({fix.category})",
            "category": fix.category,
            "source": fix.source,
            "validated_by": fix.validated_by,
            "reuse_count": len(uses),
            "reused_for": uses,
        })

        # Source ticket: the ticket named in the source field. When it is
        # a different ticket than the fix itself (T-NEW-1 <- T-005), the
        # fix was *learned from* that ticket; otherwise it *solves* it.
        m = _TICKET_RE.search(fix.source or "")
        source_ticket = m.group(1) if m else fix.ticket_id
        ticket_id = f"ticket:{source_ticket}"
        add_node(ticket_id, {
            "id": ticket_id, "type": "ticket", "ticket_id": source_ticket,
            "label": f"Ticket {source_ticket}",
        })
        label = "learned from" if source_ticket != fix.ticket_id else "solves"
        edges.append({"from": fix_id, "to": ticket_id, "label": label,
                      "evidence": fix.ticket_id})

        # Validator (person).
        person = _validator_name(fix.validated_by)
        if person:
            person_id = f"person:{person}"
            add_node(person_id, {
                "id": person_id, "type": "person", "label": person,
            })
            edges.append({"from": fix_id, "to": person_id,
                          "label": "validated by",
                          "evidence": fix.ticket_id})

        # Reviewer agent: the human-review step behind every validation.
        add_node("agent:Reviewer", {
            "id": "agent:Reviewer", "type": "agent", "label": "Reviewer",
        })
        edges.append({"from": fix_id, "to": "agent:Reviewer",
                      "label": "reviewed by",
                      "evidence": fix.ticket_id})

        # Triage / Resolver: only when a real search reused this fix.
        if uses:
            for agent in ("Triage", "Resolver"):
                agent_id = f"agent:{agent}"
                add_node(agent_id, {
                    "id": agent_id, "type": "agent", "label": agent,
                })
            cited = sorted({u["cited_by"] for u in uses})
            edges.append({"from": fix_id, "to": "agent:Triage",
                          "label": "found by",
                          "evidence": cited})
            edges.append({"from": fix_id, "to": "agent:Resolver",
                          "label": "reused by",
                          "evidence": cited})

        # Reviewer saved it: human-corrected fixes written back to Meko.
        if "human-corrected" in (fix.source or ""):
            edges.append({"from": fix_id, "to": "agent:Reviewer",
                          "label": "saved by",
                          "evidence": fix.ticket_id})

    node_list = sorted(nodes.values(), key=lambda n: (n["type"], n["id"]))
    return {
        "nodes": node_list,
        "edges": edges,
        "counts": {
            "fixes": sum(1 for n in node_list if n["type"] == "fix"),
            "tickets": sum(1 for n in node_list if n["type"] == "ticket"),
            "people": sum(1 for n in node_list if n["type"] == "person"),
            "agents": sum(1 for n in node_list if n["type"] == "agent"),
            "nodes": len(node_list),
            "edges": len(edges),
            "total_reuses": sum(len(v) for v in reuse.values()),
        },
        "mode": client.mode,
    }


def build_timeline(client: MekoClient, run_date: str | None = None) -> list[dict]:
    """Dated timeline of the shared memory.

    One "validated" event per validated fix, dated from the seed data
    (validated_at), plus a "learned" event for each fix learned in a
    demo run (T-NEW-1: no validated_at in the seed — dated with the
    demo run date, Asia/Singapore, since that is where the demo runs).
    Sorted oldest first.
    """
    run_date = run_date or datetime.now(_SINGAPORE_TZ).date().isoformat()
    validated_at = {
        t["ticket_id"]: t.get("validated_at")
        for t in _seed_tickets(client)
    }
    events: list[dict] = []
    for fix in validated_fixes(client):
        if fix.ticket_id in validated_at and validated_at[fix.ticket_id]:
            events.append({
                "date": validated_at[fix.ticket_id],
                "type": "validated",
                "ticket_id": fix.ticket_id,
                "summary": (
                    f"Fix {fix.ticket_id} validated by "
                    f"{_validator_name(fix.validated_by) or 'unknown'} "
                    f"(source: {fix.source})"
                ),
            })
        else:
            # Learned in a demo run, not part of the seed.
            events.append({
                "date": run_date,
                "type": "learned",
                "ticket_id": fix.ticket_id,
                "summary": (
                    f"Fix {fix.ticket_id} learned from a human correction "
                    f"in the demo run (source: {fix.source})"
                ),
            })
    return sorted(events, key=lambda e: (e["date"], e["ticket_id"]))


# ---------------------------------------------------------------------------
# Feature 2 — stale-memory detection + re-validation
# ---------------------------------------------------------------------------

def check_stale(client: MekoClient) -> dict:
    """Flag validated fixes whose source policy is out of date.

    Returns {"stale": [...], "ok": [...], "checked": n, "stale_count": n}.
    Each stale entry: ticket_id, fix, source, policy, old_version,
    current_version, what_changed, changed_on, status
    ("stale — needs re-validation").
    """
    stale, ok = [], []
    for fix in validated_fixes(client):
        info = is_stale(fix.source)
        if info is None:
            ok.append(fix.ticket_id)
        else:
            stale.append({
                "ticket_id": fix.ticket_id,
                "fix": fix.fix,
                "source": fix.source,
                "policy": info["policy"],
                "old_version": info["old_version"],
                "current_version": info["current_version"],
                "changed_on": info["changed_on"],
                "what_changed": info["what_changed"],
                "status": info["status"],
            })
    return {"stale": stale, "ok": sorted(ok),
            "checked": len(stale) + len(ok), "stale_count": len(stale)}


def _delete_live_memories_for_ticket(client: MekoClient, ticket_id: str) -> int:
    """Delete live memories for one ticket (live mode only).

    Same approach as MekoClient.reset_live_demo_state: find the memory
    by search (metadata carries ticket_id), fall back to a text scan of
    memory_get_all. Needed so re-validating a fix live replaces the
    old record instead of leaving two versions of it in the datapack.
    Returns the number deleted.
    """
    if client.mode != "live":
        return 0
    deleted = 0
    seen: set[str] = set()

    def _delete(memory_id: str) -> None:
        nonlocal deleted
        if not memory_id or memory_id in seen:
            return
        seen.add(memory_id)
        conv = client._ensure_conversation()
        client._live().call_tool("memory_delete_by_id", {
            "memory_id": memory_id,
            "agent_id": "support-memory:contextcon",
            "conversation_id": conv,
            "datapack_id": client.datapack_id,
        })
        deleted += 1

    record = next((r for r in client._local.records if r.ticket_id == ticket_id), None)
    queries = [ticket_id]
    if record is not None:
        queries.append(record.customer_issue)
    for query in queries:
        for hit in client._live_search(query, top_k=10):
            if hit.record.ticket_id == ticket_id and hit.record.live_memory_id:
                _delete(hit.record.live_memory_id)
    for mem in client._live_list_all():
        text = mem.get("data", "") or ""
        m = _TICKET_RE.search(text)
        if m and m.group(1) == ticket_id and mem.get("id"):
            _delete(str(mem["id"]))
    return deleted


def revalidate_fix(client: MekoClient, ticket_id: str, corrected_fix: str,
                   validator: str) -> MemoryRecord:
    """Human re-validation of a stale fix.

    Saves the corrected fix with the source bumped to the current
    policy version, which clears the stale flag (check_stale compares
    versions). In live mode the old record is deleted first so the
    datapack holds exactly one version of the fix. Returns the saved
    record.
    """
    record = next((r for r in client._local.records if r.ticket_id == ticket_id), None)
    if record is None:
        raise ValueError(f"no fix with ticket_id {ticket_id} in the store")
    if client.mode == "live":
        _delete_live_memories_for_ticket(client, ticket_id)
    updated = MemoryRecord(
        ticket_id=record.ticket_id,
        category=record.category,
        customer_issue=record.customer_issue,
        fix=corrected_fix,
        source=bump_source_to_current(record.source),
        validated_by=validator,
        validated_fix=True,
        resolution_time_minutes=record.resolution_time_minutes,
    )
    client.save_memory(updated)
    return updated


# ---------------------------------------------------------------------------
# What-if comparison: the same issues, with Meko vs without it
# ---------------------------------------------------------------------------

def compare_with_without_meko(client: MekoClient, issues: list[str],
                              *, enforce_freshness: bool = False) -> dict:
    """Resolve ``issues`` twice: with Meko, and as if Meko did not exist.

    With Meko: the real Triage + Resolver, so reuse, tokens sent and
    time come from real searches (reuse = ~5 min, new = ~18 min, the
    seed-data baselines in agents.py). Without Meko: every issue is
    diagnosed from scratch — reuse 0%, tokens = stuffing the full
    history every turn, time = 18 min each. Token counts are estimated
    (1 token ≈ 4 chars), as in the demo.
    """
    triage = Triage(client)
    resolver = Resolver(client, enforce_freshness=enforce_freshness)

    with_rows, total_sent, total_time = [], 0, 0
    for issue in issues:
        res = resolver.resolve(issue, triage.triage(issue))
        minutes = BASELINE_REUSE_MINUTES if res.reused else BASELINE_NEW_MINUTES
        total_sent += res.trace.tokens_sent
        total_time += minutes
        with_rows.append({
            "issue": issue, "reused": res.reused,
            "action": res.action,
            "ticket_id": res.hit.record.ticket_id if res.hit else None,
            "tokens_sent": res.trace.tokens_sent,
            "minutes": minutes,
        })
    reused = sum(1 for r in with_rows if r["reused"])

    _, stuffed_per_issue = client.token_comparison("")
    without_rows = [{
        "issue": issue, "reused": False, "action": "diagnosed_from_scratch",
        "ticket_id": None, "tokens_sent": stuffed_per_issue,
        "minutes": BASELINE_NEW_MINUTES,
    } for issue in issues]
    total_stuffed = stuffed_per_issue * len(issues)
    total_without_time = BASELINE_NEW_MINUTES * len(issues)

    n = max(1, len(issues))
    return {
        "issues": len(issues),
        "with_meko": {
            "reused": reused,
            "reuse_rate": round(reused / n, 2),
            "tokens_sent_total": total_sent,
            "time_minutes_total": total_time,
        },
        "without_meko": {
            "reused": 0,
            "reuse_rate": 0.0,
            "tokens_sent_total": total_stuffed,
            "time_minutes_total": total_without_time,
        },
        "savings": {
            "tokens_saved": total_stuffed - total_sent,
            "tokens_saved_pct": round(
                100 * (total_stuffed - total_sent) / max(1, total_stuffed), 1),
            "minutes_saved": total_without_time - total_time,
        },
        "per_issue": {"with_meko": with_rows, "without_meko": without_rows},
        "notes": (
            "Token counts are estimated (1 token ≈ 4 chars). Time uses the "
            "seed-data baselines: a reused fix ~5 min, a new issue diagnosed "
            "from scratch ~18 min. Without Meko every issue is new, and "
            "every turn stuffs the full history."
        ),
    }
