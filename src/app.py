"""Support Memory — FastAPI backend (ContextCon Theme 02).

Serves the web UI from web/ and a JSON API over the same agents that
power src/demo.py (Triage / Resolver / Reviewer, all sharing one Meko
datapack via MekoClient).

Run (after deps, see requirements.txt / web/README.md):
    python3 src/app.py          # http://127.0.0.1:8000

Mode:
  * Default is local fallback — fully offline, no keys needed.
  * Live Meko: pass ?live=1 on any API call, or set
    SUPPORT_MEMORY_LIVE=1. Live is used only when MEKO_MCP_URL and
    MEKO_API_KEY are configured (env or .env); if live is requested
    but unavailable the API still answers in local-fallback mode and
    says so honestly ("live_error" + "mode": "local-fallback").
  * Every API response includes "mode": "live" | "local-fallback".

No API key is ever printed, logged, or returned by this module.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

# `python3 src/app.py` must work with the system python too: if fastapi
# is not importable, re-exec under the repo venv (created by the install
# step) instead of failing. `pip install --user -r requirements.txt`
# also satisfies this and then no re-exec happens.
try:
    import fastapi  # noqa: F401
except ImportError:
    venv_python = ROOT / ".venv" / "bin" / "python"
    if venv_python.exists():
        os.execv(str(venv_python), [str(venv_python), __file__, *sys.argv])
    raise

sys.path.insert(0, str(SRC))

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agents import BASELINE_NEW_MINUTES, BASELINE_REUSE_MINUTES, Resolver, Reviewer, Triage
from features import check_stale
from meko_client import MekoClient, MemoryRecord

DATAPACK = "support_memory_datapack"

# The scripted demo loop (same issues as src/demo.py).
ISSUE_REPEAT = "My parcel arrived damaged, the mug is cracked. I want a refund."
ISSUE_NEW = "My promo code WELCOME10 says invalid at checkout, but it is still in date."
ISSUE_NEW_AGAIN = "WELCOME10 is not working for me at checkout, it says invalid."
CORRECTED_FIX = (
    "WELCOME10 needs a minimum spend of $50 and excludes sale items — "
    "that is why it shows invalid, not because it expired. Check the "
    "cart total and excluded categories first, then either apply the "
    "code once the cart qualifies or offer an equivalent 10% code that "
    "covers sale items."
)

app = FastAPI(title="Support Memory", version="0.1.0")


# ---------------------------------------------------------------------------
# Client handling
# ---------------------------------------------------------------------------

def _seed_category_map() -> dict[str, str]:
    data = json.loads((ROOT / "data" / "seed_tickets.json").read_text())
    return {t["ticket_id"]: t["category"] for t in data["tickets"]}


def _live_records(client: MekoClient) -> list[MemoryRecord]:
    """Validated fixes read directly from the live datapack.

    memory_get_all returns text only (no metadata), so the category is
    recovered from the seed map and every live memory counts as a
    validated fix — by construction the datapack only holds those.
    Returns [] on any error; callers fall back to the local mirror.
    """
    categories = _seed_category_map()
    categories.setdefault("T-NEW-1", "promo_code_not_applying")
    records: list[MemoryRecord] = []
    for mem in client._live_list_all():
        text = mem.get("data", "") or ""
        if not text.strip():
            continue
        record = MemoryRecord.from_memory_text(text, {})
        record.category = categories.get(record.ticket_id, "")
        record.validated_fix = True
        records.append(record)
    return records


def make_client(live_flag: bool | None) -> tuple[MekoClient, str | None]:
    """Build a client for this request.

    live_flag: ?live=1 / ?live=0, or None (then SUPPORT_MEMORY_LIVE=1
    enables live). Returns (client, live_error) — live_error is set
    when live was requested but could not be used.
    """
    if live_flag is None:
        want_live = os.environ.get("SUPPORT_MEMORY_LIVE") == "1"
    else:
        want_live = live_flag
    client = MekoClient(live=want_live)
    live_error: str | None = None
    if want_live and client.mode != "live":
        live_error = (
            "Live Meko requested but MEKO_MCP_URL / MEKO_API_KEY are not "
            "configured; running in local fallback. No live response is "
            "shown or claimed."
        )
    if client.mode == "live":
        try:
            # Idempotent: only adds seed fixes missing from live. The
            # local store is left alone — it is the 12-ticket seed
            # fixture, not a mirror to be overwritten by live reads.
            client.ensure_live_seed()
        except Exception as exc:  # live is best-effort; never crash the API
            live_error = f"Live Meko reachable but datapack check failed: {type(exc).__name__}"
    return client, live_error


def _live_memory_count(client: MekoClient) -> int | None:
    if client.mode != "live":
        return None
    try:
        status = client.live_datapack_status()
        count = status.get("memory_count")
        return int(count) if count is not None else None
    except Exception:
        return None


def _status_payload(client: MekoClient, live_error: str | None) -> dict:
    if client.mode == "live":
        try:
            live_records = _live_records(client)
            validated, total = len(live_records), len(live_records)
        except Exception:
            validated, total = client.validated_fix_count(), client.total_records()
    else:
        validated, total = client.validated_fix_count(), client.total_records()
    payload: dict = {
        "mode": client.mode,
        "datapack": client.datapack,
        "validated_fix_count": validated,
        "total_records": total,
        "reuse_threshold": client.reuse_threshold,
        "live_memory_count": _live_memory_count(client),
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


def _fix_payload(record: MemoryRecord) -> dict:
    return {
        "ticket_id": record.ticket_id,
        "category": record.category,
        "issue": record.customer_issue,
        "fix": record.fix,
        "source": record.source,
        "validated_by": record.validated_by,
        "validated_fix": record.validated_fix,
        "resolution_time_minutes": record.resolution_time_minutes,
    }


def _resolve_payload(client: MekoClient, issue: str, channel: str | None,
                     live_error: str | None) -> dict:
    triage, resolver = Triage(client), Resolver(client)
    hits = triage.triage(issue)
    res = resolver.resolve(issue, hits)
    hit = res.hit
    payload: dict = {
        "mode": client.mode,
        "issue": issue,
        "channel": channel,
        "answer": res.answer,
        "action": res.action,
        "reused": res.reused,
        "hit": (
            {
                "ticket_id": hit.record.ticket_id,
                "score": round(hit.score, 2),
                "source": hit.record.source,
                "validated_by": hit.record.validated_by,
                "category": hit.record.category,
                "issue": hit.record.customer_issue,
            }
            if hit else None
        ),
        "trace": {
            "steps": res.trace.steps,
            "action": res.trace.action,
        },
        "tokens_sent": res.trace.tokens_sent,
        "tokens_if_stuffed": res.trace.tokens_if_stuffed,
        "tokens_saved": res.trace.tokens_if_stuffed - res.trace.tokens_sent,
        "tokens_estimated": True,
        "elapsed_seconds": round(res.elapsed_seconds, 4),
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


def _demo_metrics(results: list, validated_fix_count: int, total_records: int) -> dict:
    reused = sum(1 for r in results if r.reused)
    total = len(results)
    sent = sum(r.trace.tokens_sent for r in results)
    stuffed = sum(r.trace.tokens_if_stuffed for r in results)
    minutes_saved = reused * (BASELINE_NEW_MINUTES - BASELINE_REUSE_MINUTES)
    return {
        "reuse_rate": f"{reused}/{total}",
        "reuse_percent": round(100 * reused / total) if total else 0,
        "reused_count": reused,
        "total_issues": total,
        "tokens_sent": sent,
        "tokens_if_stuffed": stuffed,
        "tokens_saved": stuffed - sent,
        "tokens_saved_percent": round(100 * (stuffed - sent) / max(1, stuffed)),
        "tokens_estimated": True,
        "time_saved_minutes": minutes_saved,
        "time_saved_note": (
            "Seed-data baselines: a new issue takes ~18 min to diagnose, "
            "a reused fix ~5 min — so each reuse saves ~13 min."
        ),
        "validated_fix_count": validated_fix_count,
        "total_records": total_records,
    }


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class ResolveRequest(BaseModel):
    issue: str = Field(..., min_length=1)
    channel: str | None = "chat"


class ReviewRequest(BaseModel):
    issue: str = Field(..., min_length=1)
    draft: str = ""
    corrected_fix: str = Field(..., min_length=1)
    category: str = "promo_code_not_applying"
    validator: str | None = None


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.get("/api/status")
def status(live: bool | None = Query(default=None)):
    client, live_error = make_client(live)
    return _status_payload(client, live_error)


@app.get("/api/memory")
def memory(live: bool | None = Query(default=None)):
    client, live_error = make_client(live)
    if client.mode == "live":
        try:
            records = _live_records(client)
            source = "live Meko datapack (read directly)"
        except Exception:
            records = [r for r in client._local.records if r.validated_fix]
            source = "local mirror (live read failed)"
    else:
        records = [r for r in client._local.records if r.validated_fix]
        source = "local fallback store"
    fixes = [_fix_payload(r) for r in records]
    payload: dict = {
        "mode": client.mode,
        "datapack": client.datapack,
        "count": len(fixes),
        "source": source,
        "fixes": fixes,
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


@app.get("/api/stale")
def stale(live: bool | None = Query(default=None)):
    """Gentle stale-memory check: which validated fixes cite an old policy version."""
    client, live_error = make_client(live)
    report = check_stale(client)
    payload: dict = {"mode": client.mode, **report}
    if live_error:
        payload["live_error"] = live_error
    return payload


@app.get("/api/tickets")
def tickets(live: bool | None = Query(default=None)):
    # Seed tickets are static fixture data — same in both modes.
    client, live_error = make_client(live)
    data = json.loads((ROOT / "data" / "seed_tickets.json").read_text())
    payload: dict = {
        "mode": client.mode,
        "datapack": data.get("datapack", DATAPACK),
        "count": len(data["tickets"]),
        "tickets": data["tickets"],
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


@app.post("/api/resolve")
def resolve(req: ResolveRequest, live: bool | None = Query(default=None)):
    client, live_error = make_client(live)
    return _resolve_payload(client, req.issue, req.channel, live_error)


@app.post("/api/review")
def review(req: ReviewRequest, live: bool | None = Query(default=None)):
    client, live_error = make_client(live)
    # In live mode the learned fix (T-NEW-1) is a single slot: delete the
    # previous one first so a corrected save does not duplicate it live.
    if client.mode == "live":
        try:
            client.reset_live_demo_state()
        except Exception:
            pass
    reviewer = Reviewer(client)
    record = reviewer.review(
        req.issue, req.draft,
        corrected_fix=req.corrected_fix,
        category=req.category,
        validator=req.validator or "human reviewer: Y. Chen (demo)",
    )
    payload: dict = {
        "mode": client.mode,
        "saved": _fix_payload(record),
        "validated_fix_count": client.validated_fix_count(),
        "total_records": client.total_records(),
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


@app.get("/api/metrics")
def metrics(live: bool | None = Query(default=None)):
    """Metrics from a built-in demo run of the 3-issue loop.

    Runs in-memory against a throwaway local store (temp dir) so this
    read-only endpoint never mutates the real datapack. Token counts
    are estimated (1 token ≈ 4 chars); resolution times are seed-data
    baselines, not live measurements.
    """
    client, live_error = make_client(live)
    with tempfile.TemporaryDirectory(prefix="support-memory-metrics-") as tmp:
        demo_client = MekoClient(
            seed_path=ROOT / "data" / "seed_tickets.json",
            state_path=Path(tmp) / "local_datapack.json",
            live=False,
        )
        triage, resolver, reviewer = Triage(demo_client), Resolver(demo_client), Reviewer(demo_client)
        results = []
        results.append(resolver.resolve(ISSUE_REPEAT, triage.triage(ISSUE_REPEAT)))
        res2 = resolver.resolve(ISSUE_NEW, triage.triage(ISSUE_NEW))
        results.append(res2)
        reviewer.review(ISSUE_NEW, res2.answer, corrected_fix=CORRECTED_FIX,
                        category="promo_code_not_applying")
        results.append(resolver.resolve(ISSUE_NEW_AGAIN, triage.triage(ISSUE_NEW_AGAIN)))
        demo_metrics = _demo_metrics(results, demo_client.validated_fix_count(),
                                     demo_client.total_records())
    payload: dict = {
        "mode": client.mode,
        "computed_from": "in-memory 3-issue demo loop (throwaway local store; token counts estimated)",
        "issues": [
            {"issue": ISSUE_REPEAT, "reused": results[0].reused,
             "tokens_sent": results[0].trace.tokens_sent,
             "tokens_if_stuffed": results[0].trace.tokens_if_stuffed},
            {"issue": ISSUE_NEW, "reused": results[1].reused,
             "tokens_sent": results[1].trace.tokens_sent,
             "tokens_if_stuffed": results[1].trace.tokens_if_stuffed},
            {"issue": ISSUE_NEW_AGAIN, "reused": results[2].reused,
             "tokens_sent": results[2].trace.tokens_sent,
             "tokens_if_stuffed": results[2].trace.tokens_if_stuffed},
        ],
        **demo_metrics,
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


@app.get("/api/graph")
def graph(live: bool | None = Query(default=None)):
    """Memory graph + timeline.

    Uses the features module (src/features.py) when available — its
    graph is computed from real Triage searches, with evidence on
    every edge — and falls back to a simple built-in builder if the
    import fails. In live mode the graph is computed from the live
    datapack: live records are swapped into the client's in-memory
    store for this request only (never persisted), so the 12-ticket
    local seed file is left alone.
    """
    client, live_error = make_client(live)
    if client.mode == "live":
        try:
            client._local.records = _live_records(client)  # in-memory only
        except Exception:
            pass  # fall back to the local mirror
    try:
        from features import build_memory_graph, build_timeline

        g = build_memory_graph(client)
        tl = build_timeline(client)
        payload: dict = {
            "mode": client.mode,
            "datapack": client.datapack,
            "source": "src/features.py (computed from real Triage searches)",
            "nodes": g["nodes"],
            "edges": [
                {"from": e["from"], "to": e["to"], "relation": e["label"],
                 "evidence": e.get("evidence")}
                for e in g["edges"]
            ],
            "counts": g["counts"],
            "timeline": [
                {"date": e["date"], "event": e["summary"],
                 "ticket_id": e["ticket_id"], "kind": e["type"]}
                for e in tl
            ],
        }
    except Exception:
        payload = _simple_graph_payload(client)
    if live_error:
        payload["live_error"] = live_error
    return payload


def _simple_graph_payload(client: MekoClient) -> dict:
    """Fallback graph (used only if src/features.py cannot be imported).

    Nodes = validated fixes + tickets + agents; edges = "solved by",
    "reused by", "validated by", "learned from"; timeline = seed
    validation dates + the learned-fix event.
    """
    data = json.loads((ROOT / "data" / "seed_tickets.json").read_text())
    fixes = [r for r in client._local.records if r.validated_fix]
    tickets = data["tickets"]

    nodes: list[dict] = []
    edges: list[dict] = []
    validators: dict[str, str] = {}

    for name, label, desc in [
        ("agent:triage", "Triage", "Searches Meko memory first, before any diagnosis."),
        ("agent:resolver", "Resolver", "Reuses a validated fix, or drafts a new one."),
        ("agent:reviewer", "Reviewer", "Human-in-the-loop: approves or corrects drafts."),
    ]:
        nodes.append({"id": name, "type": "agent", "label": label, "description": desc})

    for t in tickets:
        nodes.append({
            "id": f"ticket:{t['ticket_id']}",
            "type": "ticket",
            "label": t["ticket_id"],
            "category": t["category"],
            "issue": t["customer_issue"],
            "created": t.get("created"),
            "validated_fix": bool(t.get("validated_fix")),
        })

    for r in fixes:
        nodes.append({
            "id": f"fix:{r.ticket_id}",
            "type": "memory",
            "label": r.ticket_id,
            "category": r.category,
            "issue": r.customer_issue,
            "fix": r.fix,
            "source": r.source,
            "validated_by": r.validated_by,
        })
        edges.append({"from": f"ticket:{r.ticket_id}", "to": f"fix:{r.ticket_id}",
                      "relation": "solved by"})
        edges.append({"from": "agent:resolver", "to": f"fix:{r.ticket_id}",
                      "relation": "reused by"})
        if r.validated_by:
            key = r.validated_by
            if key not in validators:
                vid = f"validator:{len(validators) + 1}"
                validators[key] = vid
                nodes.append({"id": vid, "type": "validator", "label": key})
            edges.append({"from": f"fix:{r.ticket_id}", "to": validators[key],
                          "relation": "validated by"})
        if r.ticket_id == "T-NEW-1":
            edges.append({"from": f"fix:{r.ticket_id}", "to": "ticket:T-005",
                          "relation": "learned from"})

    timeline: list[dict] = []
    for t in tickets:
        if t.get("validated_at"):
            timeline.append({
                "date": t["validated_at"],
                "event": f"Fix validated: {t['ticket_id']} ({t['category']})",
                "ticket_id": t["ticket_id"],
                "kind": "validated",
            })
    if any(r.ticket_id == "T-NEW-1" for r in fixes):
        timeline.append({
            "date": date.today().isoformat(),
            "event": "Fix learned in demo: T-NEW-1 (WELCOME10 promo code) — human-corrected, saved to Meko",
            "ticket_id": "T-NEW-1",
            "kind": "learned",
        })
    timeline.sort(key=lambda e: e["date"])

    return {
        "mode": client.mode,
        "datapack": client.datapack,
        "source": "built-in fallback (src/features.py unavailable)",
        "nodes": nodes,
        "edges": edges,
        "timeline": timeline,
    }


@app.post("/api/run-demo")
def run_demo(live: bool | None = Query(default=None)):
    """Run the full 4-step demo loop and return every step + metrics.

    Local mode: resets the local store to the clean seed first, so step
    3 is genuinely new on every run. Live mode: deletes the learned
    T-NEW-1 fix and re-seeds, same as `python3 src/demo.py --live`.
    """
    if live is None:
        want_live = os.environ.get("SUPPORT_MEMORY_LIVE") == "1"
    else:
        want_live = live

    if want_live:
        client, live_error = make_client(True)
        if client.mode == "live":
            try:
                client.reset_live_demo_state()
                client.ensure_live_seed()
            except Exception as exc:
                live_error = f"Live demo reset failed: {type(exc).__name__}"
    else:
        state_path = ROOT / "data" / "local_datapack.json"
        if state_path.exists():
            state_path.unlink()
        client, live_error = make_client(False)

    triage, resolver, reviewer = Triage(client), Resolver(client), Reviewer(client)
    results: list = []

    # Step 1 — repeat issue arrives.
    res1 = resolver.resolve(ISSUE_REPEAT, triage.triage(ISSUE_REPEAT))
    results.append(res1)
    step1 = {"step": 1, "title": "Repeat issue arrives", "kind": "resolve",
             "issue": ISSUE_REPEAT, **_resolution_json(res1)}

    # Step 2 — the fix is reused (the outcome of step 1, shown as its own
    # beat so the UI can animate Triage -> Resolver -> reuse).
    step2 = {"step": 2, "title": "Fix reused from memory", "kind": "reuse",
             "issue": ISSUE_REPEAT, **_resolution_json(res1)}

    # Step 3 — new issue: draft, human corrects, fix saved to Meko.
    res2 = resolver.resolve(ISSUE_NEW, triage.triage(ISSUE_NEW))
    results.append(res2)
    record = reviewer.review(ISSUE_NEW, res2.answer, corrected_fix=CORRECTED_FIX,
                             category="promo_code_not_applying")
    step3 = {"step": 3, "title": "New issue — draft, human correction, saved to Meko",
             "kind": "learn", "issue": ISSUE_NEW, **_resolution_json(res2),
             "corrected_fix": CORRECTED_FIX,
             "saved_record": _fix_payload(record)}

    # Step 4 — same issue again, solved instantly from memory.
    res3 = resolver.resolve(ISSUE_NEW_AGAIN, triage.triage(ISSUE_NEW_AGAIN))
    results.append(res3)
    step4 = {"step": 4, "title": "Same issue again — instant from memory",
             "kind": "resolve", "issue": ISSUE_NEW_AGAIN, **_resolution_json(res3)}

    payload: dict = {
        "mode": client.mode,
        "steps": [step1, step2, step3, step4],
        "metrics": _demo_metrics(results, client.validated_fix_count(),
                                 client.total_records()),
    }
    if live_error:
        payload["live_error"] = live_error
    return payload


def _resolution_json(res) -> dict:
    hit = res.hit
    return {
        "answer": res.answer,
        "action": res.action,
        "reused": res.reused,
        "hit": (
            {
                "ticket_id": hit.record.ticket_id,
                "score": round(hit.score, 2),
                "source": hit.record.source,
                "validated_by": hit.record.validated_by,
                "category": hit.record.category,
            }
            if hit else None
        ),
        "trace_steps": res.trace.steps,
        "tokens_sent": res.trace.tokens_sent,
        "tokens_if_stuffed": res.trace.tokens_if_stuffed,
        "tokens_saved": res.trace.tokens_if_stuffed - res.trace.tokens_sent,
        "tokens_estimated": True,
        "elapsed_seconds": round(res.elapsed_seconds, 4),
    }


# ---------------------------------------------------------------------------
# Frontend (served at /)
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "web" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1",
                port=int(os.environ.get("PORT", "8000")), log_level="info")
