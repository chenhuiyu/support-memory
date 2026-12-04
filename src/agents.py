"""The three support agents. All three share ONE Meko datapack.

- Triage: searches memory FIRST, before any diagnosis. If a validated
  fix exists, the issue is a repeat — do not re-diagnose it.
- Resolver: reuses a validated fix (citing its source ticket), or drafts
  a new fix when memory has nothing. A draft is never presented as
  validated, and never written to memory unreviewed.
- Reviewer (human-in-the-loop): approves or corrects a draft. Only a
  corrected/approved fix is saved back to Meko — that is how the system
  learns, and why the next identical issue is instant.

No paid LLM API is used in this scaffold: the Resolver's draft is a
rule-based template per category, so the memory loop — the thing being
judged — runs offline. Swapping the draft step for an LLM call is a
one-function change (see Resolver.draft_fix).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from meko_client import DecisionTrace, MekoClient, MemoryRecord, SearchHit
from policies import filter_stale

# A validated fix is reused only when the memory match is this strong.
REUSE_THRESHOLD = 0.30

# Baseline from the seed data: a new issue that has to be diagnosed from
# scratch took 14-22 min in the past tickets (mean of the unvalidated
# tickets). A reused fix took 4-6 min. These are seed-data figures, not
# live measurements — demo.py prints them as such.
BASELINE_NEW_MINUTES = 18
BASELINE_REUSE_MINUTES = 5


@dataclass
class Resolution:
    answer: str
    action: str
    hit: SearchHit | None
    trace: DecisionTrace
    elapsed_seconds: float
    reused: bool


class Triage:
    """Search memory first. Never diagnose a problem already solved."""

    def __init__(self, meko: MekoClient) -> None:
        self.meko = meko

    def triage(self, issue: str) -> list[SearchHit]:
        return self.meko.search_memory(issue, validated_only=True, top_k=3)


class Resolver:
    """Reuse a validated fix, or draft a new one for human review.

    With enforce_freshness=True (demo --features mode), hits whose
    source policy has moved on are dropped before the reuse decision,
    so a stale fix is never silently reused — the Resolver drafts
    instead and the trace says why. Default False: the plain demo
    loop is unchanged.
    """

    def __init__(self, meko: MekoClient, *, enforce_freshness: bool = False) -> None:
        self.meko = meko
        self.enforce_freshness = enforce_freshness

    def resolve(self, issue: str, hits: list[SearchHit]) -> Resolution:
        started = time.perf_counter()
        threshold = getattr(self.meko, "reuse_threshold", REUSE_THRESHOLD)
        stale_hits: list[SearchHit] = []
        if self.enforce_freshness:
            hits, stale_hits = filter_stale(hits)
        hit = hits[0] if hits and hits[0].score >= threshold else None
        if hit is not None:
            retrieved = f"{hit.record.customer_issue} -> {hit.record.fix}"
            sent, stuffed = self.meko.token_comparison(retrieved)
            trace = DecisionTrace(
                issue=issue,
                action="reuse_validated_fix",
                memory_hit=hit,
                tokens_sent=sent,
                tokens_if_stuffed=stuffed,
                steps=[
                    "Triage searched Meko before diagnosing.",
                    f"Found validated fix {hit.record.ticket_id} "
                    f"(score {hit.score:.2f}, validated by "
                    f"{hit.record.validated_by}).",
                    "Resolver reused the fix verbatim and cited its source.",
                    "No new diagnosis, no rework.",
                ],
            )
            return Resolution(
                answer=hit.record.fix,
                action="reuse_validated_fix",
                hit=hit,
                trace=trace,
                elapsed_seconds=time.perf_counter() - started,
                reused=True,
            )

        # No validated fix: draft, do not guess, do not save yet.
        draft = self.draft_fix(issue)
        sent, stuffed = self.meko.token_comparison(draft)
        steps = [
            "Triage searched Meko before diagnosing.",
            "No validated fix found — this is a new issue.",
        ]
        for stale in stale_hits:
            info = getattr(stale, "stale", {}) or {}
            steps.append(
                f"Stale fix {stale.record.ticket_id} was NOT reused: its source "
                f"{info.get('policy', '?')} v{info.get('old_version', '?')} is "
                f"behind the current v{info.get('current_version', '?')} — "
                f"drafting instead, needs human re-validation."
            )
        steps += [
            "Resolver drafted a fix from the ticket text (rule-based draft).",
            "Draft goes to a human reviewer. Nothing is saved to Meko yet.",
        ]
        trace = DecisionTrace(
            issue=issue,
            action="draft_new_fix",
            memory_hit=None,
            tokens_sent=sent,
            tokens_if_stuffed=stuffed,
            steps=steps,
        )
        return Resolution(
            answer=draft,
            action="draft_new_fix",
            hit=None,
            trace=trace,
            elapsed_seconds=time.perf_counter() - started,
            reused=False,
        )

    def draft_fix(self, issue: str) -> str:
        """Rule-based draft. Replace with an LLM call to keep the same
        interface: input = issue text, output = one draft fix string."""
        low = issue.lower()
        if "promo" in low or "code" in low or "discount" in low:
            return (
                "Draft: check whether the code has a minimum spend or "
                "excluded categories before telling the customer it is "
                "expired. (Unvalidated — needs human review.)"
            )
        if "refund" in low or "damaged" in low:
            return (
                "Draft: ask for a photo, then refund to the original payment "
                "method. (Unvalidated — needs human review.)"
            )
        return (
            "Draft: acknowledge the issue, check the order and the relevant "
            "policy, then propose the next step to the customer. "
            "(Unvalidated — needs human review.)"
        )


class Reviewer:
    """Human-in-the-loop. The human's correction is what gets remembered."""

    def __init__(self, meko: MekoClient) -> None:
        self.meko = meko

    def review(self, issue: str, draft: str, *,
               corrected_fix: str, category: str,
               validator: str = "human reviewer: Y. Chen (demo)") -> MemoryRecord:
        """Approve/correct a draft, then write the corrected fix to Meko.

        In the demo the correction is scripted (the script IS the human).
        In the real UI this is where a support lead edits the draft.
        """
        record = MemoryRecord(
            ticket_id="T-NEW-1",
            category=category,
            customer_issue=issue,
            fix=corrected_fix,
            source="human-corrected fix, from ticket T-005 pattern + promo terms",
            validated_by=validator,
            validated_fix=True,
            resolution_time_minutes=BASELINE_NEW_MINUTES,
        )
        self.meko.save_memory(record)
        return record
