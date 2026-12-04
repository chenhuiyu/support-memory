"""Tests for the creative features: memory graph / timeline,
stale-memory detection + re-validation, and the what-if comparison.

Stdlib unittest only. Run from the repo root:
  python3 -m unittest discover -s tests -v

All tests run against the LOCAL fallback store in a temp directory
(no live Meko, no .env needed), except the two demo subprocess tests,
which run `python3 src/demo.py` exactly as a user would and check its
printed output. Those two delete data/local_datapack.json afterwards —
the demo regenerates it from the seed on the next run.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents import Resolver, Reviewer, Triage  # noqa: E402
from features import (DEMO_REPEAT_ISSUES, build_memory_graph,  # noqa: E402
                      build_timeline, check_stale, compare_with_without_meko,
                      revalidate_fix)
from meko_client import MekoClient  # noqa: E402
from policies import filter_stale, is_stale, parse_policy_source  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SEED = REPO / "data" / "seed_tickets.json"
SEED_TICKET_IDS = {t["ticket_id"] for t in json.loads(SEED.read_text())["tickets"]}

DAMAGED_ISSUE = DEMO_REPEAT_ISSUES[0]
PROMO_ISSUE = "My promo code WELCOME10 says invalid at checkout, but it is still in date."
PROMO_REPEAT = DEMO_REPEAT_ISSUES[1]
CORRECTED_PROMO = (
    "WELCOME10 needs a minimum spend of $50 and excludes sale items — "
    "that is why it shows invalid, not because it expired."
)
CORRECTED_T001 = (
    "Apologise, ask for a photo of the damage BEFORE issuing any refund, "
    "then issue a full refund to the original payment method within 3-5 "
    "business days and offer a free replacement."
)


def fresh_client(tmpdir: str) -> MekoClient:
    return MekoClient(seed_path=SEED, state_path=Path(tmpdir) / "state.json",
                      live=False)


def client_with_learned_fix(tmpdir: str) -> MekoClient:
    """Fresh client + the T-NEW-1 fix the demo learns in step 3b."""
    meko = fresh_client(tmpdir)
    Reviewer(meko).review(PROMO_ISSUE, "draft",
                          corrected_fix=CORRECTED_PROMO,
                          category="promo_code_not_applying")
    return meko


class TestPolicyParsing(unittest.TestCase):
    def test_parse_versioned_source(self):
        self.assertEqual(parse_policy_source("ticket T-001 + returns policy v3.2"),
                         ("returns policy", "3.2"))
        self.assertEqual(parse_policy_source("ticket T-004 + exchange policy v2.1"),
                         ("exchange policy", "2.1"))

    def test_parse_unversioned_source(self):
        self.assertEqual(parse_policy_source("ticket T-002 + carrier SLA"),
                         ("carrier sla", None))
        self.assertEqual(parse_policy_source("ticket T-003 + payments FAQ"),
                         ("payments faq", None))

    def test_parse_unknown_source(self):
        self.assertEqual(parse_policy_source("ticket T-006"), (None, None))

    def test_is_stale(self):
        info = is_stale("ticket T-001 + returns policy v3.2")
        self.assertIsNotNone(info)
        self.assertEqual(info["old_version"], "3.2")
        self.assertEqual(info["current_version"], "3.3")
        self.assertEqual(info["status"], "stale — needs re-validation")
        self.assertIn("photo", info["what_changed"])
        self.assertIsNone(is_stale("ticket T-004 + exchange policy v2.1"))
        self.assertIsNone(is_stale("ticket T-003 + payments FAQ"))
        self.assertIsNone(is_stale("ticket T-002 + carrier SLA"))


class TestStaleDetection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.meko = fresh_client(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_flags_only_t001(self):
        report = check_stale(self.meko)
        self.assertEqual(report["checked"], 4)
        self.assertEqual(report["stale_count"], 1)
        stale_ids = [s["ticket_id"] for s in report["stale"]]
        self.assertEqual(stale_ids, ["T-001"])
        self.assertEqual(sorted(report["ok"]), ["T-002", "T-003", "T-004"])

    def test_stale_entry_fields(self):
        entry = check_stale(self.meko)["stale"][0]
        self.assertEqual(entry["ticket_id"], "T-001")
        self.assertEqual(entry["old_version"], "3.2")
        self.assertEqual(entry["current_version"], "3.3")
        self.assertEqual(entry["status"], "stale — needs re-validation")
        self.assertTrue(entry["fix"])  # the actual fix text, not a placeholder
        self.assertIn("refund", entry["fix"].lower())

    def test_filter_stale_splits_hits(self):
        hits = Triage(self.meko).triage(DAMAGED_ISSUE)
        self.assertTrue(hits and hits[0].record.ticket_id == "T-001")
        usable, stale = filter_stale(hits)
        # Only the stale fix is removed; the other (current) candidate
        # stays usable — T-002 also matches on "parcel", below reuse
        # threshold, but it is not stale so it is not filtered out.
        self.assertEqual([h.record.ticket_id for h in stale], ["T-001"])
        self.assertEqual([h.record.ticket_id for h in usable], ["T-002"])
        self.assertEqual(stale[0].stale["current_version"], "3.3")

    def test_stale_fix_not_reused_with_freshness(self):
        hits = Triage(self.meko).triage(DAMAGED_ISSUE)
        res = Resolver(self.meko, enforce_freshness=True).resolve(DAMAGED_ISSUE, hits)
        self.assertFalse(res.reused)
        self.assertEqual(res.action, "draft_new_fix")
        self.assertTrue(any("Stale fix T-001 was NOT reused" in s
                            for s in res.trace.steps))

    def test_same_fix_reused_without_freshness(self):
        hits = Triage(self.meko).triage(DAMAGED_ISSUE)
        res = Resolver(self.meko).resolve(DAMAGED_ISSUE, hits)
        self.assertTrue(res.reused)
        self.assertEqual(res.hit.record.ticket_id, "T-001")

    def test_revalidation_clears_stale(self):
        updated = revalidate_fix(self.meko, "T-001", CORRECTED_T001,
                                 "human reviewer: A. Tan (support lead)")
        self.assertEqual(updated.ticket_id, "T-001")
        self.assertEqual(updated.fix, CORRECTED_T001)
        self.assertIn("returns policy v3.3", updated.source)
        self.assertNotIn("v3.2", updated.source)
        report = check_stale(self.meko)
        self.assertEqual(report["stale_count"], 0)
        self.assertIn("T-001", report["ok"])
        # And the re-validated fix is reusable again.
        hits = Triage(self.meko).triage(DAMAGED_ISSUE)
        res = Resolver(self.meko, enforce_freshness=True).resolve(DAMAGED_ISSUE, hits)
        self.assertTrue(res.reused)
        self.assertEqual(res.hit.record.ticket_id, "T-001")
        self.assertIn("photo of the damage BEFORE", res.answer)

    def test_revalidate_unknown_ticket_raises(self):
        with self.assertRaises(ValueError):
            revalidate_fix(self.meko, "T-999", "fix", "validator")


class TestMemoryGraph(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.meko = client_with_learned_fix(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nodes_and_edges_cite_real_ticket_ids(self):
        graph = build_memory_graph(self.meko)
        known = SEED_TICKET_IDS | {"T-NEW-1"}
        for node in graph["nodes"]:
            if node["type"] in ("fix", "ticket"):
                self.assertIn(node["ticket_id"], known)
            else:  # person / agent nodes cite a name, not a ticket
                self.assertTrue(node["id"].startswith(
                    ("person:", "agent:")), node)
        for edge in graph["edges"]:
            evidence = edge["evidence"]
            ids = evidence if isinstance(evidence, list) else [evidence]
            for ticket_id in ids:
                self.assertIn(ticket_id, known | {"demo"},
                              f"edge {edge} cites unknown ticket {ticket_id}")
        self.assertEqual(graph["counts"]["fixes"], 5)  # 4 seed + T-NEW-1
        self.assertGreater(graph["counts"]["edges"], 0)

    def test_edge_labels(self):
        graph = build_memory_graph(self.meko)
        labels = {e["label"] for e in graph["edges"]}
        self.assertIn("solves", labels)
        self.assertIn("learned from", labels)  # T-NEW-1 <- T-005
        self.assertIn("validated by", labels)
        self.assertIn("reused by", labels)
        learned = [e for e in graph["edges"] if e["label"] == "learned from"]
        self.assertEqual(len(learned), 1)
        self.assertEqual(learned[0]["from"], "fix:T-NEW-1")
        self.assertEqual(learned[0]["to"], "ticket:T-005")

    def test_reuse_counts_come_from_real_search(self):
        graph = build_memory_graph(self.meko)
        by_id = {n["ticket_id"]: n for n in graph["nodes"]
                 if n["type"] == "fix"}
        # Damaged-mug issue (seed T-001 + demo repeat) reuses T-001.
        self.assertGreaterEqual(by_id["T-001"]["reuse_count"], 2)
        # Promo repeat reuses the learned fix.
        self.assertGreaterEqual(by_id["T-NEW-1"]["reuse_count"], 1)
        # Every reuse cites the issue that triggered it, by seed ticket
        # ID or "demo". (Note: the local keyword search also reuses
        # T-001 for the missing-item seed issue T-010 — "parcel" /
        # "item" overlap — which is what the real search does, so the
        # graph reports it honestly rather than hiding it.)
        uses = by_id["T-001"]["reused_for"]
        self.assertTrue(any("damaged" in u["issue"].lower() for u in uses))
        for use in uses:
            self.assertIn(use["cited_by"], SEED_TICKET_IDS | {"demo"})

    def test_graph_is_json_serialisable(self):
        json.dumps(build_memory_graph(self.meko))

    def test_timeline(self):
        events = build_timeline(self.meko, run_date="2026-12-05")
        self.assertEqual([e["date"] for e in events],
                         sorted(e["date"] for e in events))
        by_id = {e["ticket_id"]: e for e in events}
        self.assertEqual(by_id["T-001"]["date"], "2026-11-03")
        self.assertEqual(by_id["T-001"]["type"], "validated")
        self.assertEqual(by_id["T-004"]["date"], "2026-11-11")
        self.assertEqual(by_id["T-NEW-1"]["type"], "learned")
        self.assertEqual(by_id["T-NEW-1"]["date"], "2026-12-05")
        json.dumps(events)


class TestWhatIf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.meko = client_with_learned_fix(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_without_meko_nothing_is_reused_and_savings_positive(self):
        result = compare_with_without_meko(
            self.meko, [DAMAGED_ISSUE, PROMO_ISSUE, PROMO_REPEAT])
        self.assertEqual(result["without_meko"]["reused"], 0)
        self.assertEqual(result["without_meko"]["reuse_rate"], 0.0)
        # The comparison runs against memory as it stands *after* the
        # demo learned T-NEW-1, so by then all three demo issues are
        # repeats: the promo issue from step 3 is no longer new.
        self.assertEqual(result["with_meko"]["reused"], 3)
        self.assertAlmostEqual(result["with_meko"]["reuse_rate"], 1.0, places=2)
        self.assertGreater(result["savings"]["tokens_saved"], 0)
        self.assertGreater(result["savings"]["tokens_saved_pct"], 0)
        self.assertGreater(result["savings"]["minutes_saved"], 0)
        self.assertIn("estimated", result["notes"])

    def test_whatif_respects_freshness(self):
        # With freshness enforced, the stale T-001 is not reused, so the
        # damaged-mug issue costs a full re-diagnosis in the with-Meko
        # column too — the comparison stays honest about stale memory.
        result = compare_with_without_meko(
            self.meko, [DAMAGED_ISSUE, PROMO_REPEAT], enforce_freshness=True)
        self.assertEqual(result["with_meko"]["reused"], 1)  # only T-NEW-1
        self.assertEqual(result["without_meko"]["reused"], 0)
        self.assertGreater(result["savings"]["tokens_saved"], 0)


class TestDemoModes(unittest.TestCase):
    """Run the real demo as a subprocess and check its printed output."""

    def tearDown(self):
        state = REPO / "data" / "local_datapack.json"
        if state.exists():
            state.unlink()

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "src/demo.py", *args],
            cwd=REPO, capture_output=True, text=True, timeout=120)

    def test_default_demo_unchanged(self):
        proc = self._run()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("action:        reuse_validated_fix", proc.stdout)
        self.assertIn("memory hit:    T-001", proc.stdout)
        self.assertNotIn("STALE", proc.stdout)
        self.assertNotIn("Stale fix", proc.stdout)

    def test_features_demo_stale_path(self):
        proc = self._run("--features")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("STALE T-001", out)
        self.assertIn("returns policy v3.2 -> current v3.3", out)
        self.assertIn("Stale fix T-001 was NOT reused", out)
        self.assertIn("Human re-validates the stale fix", out)
        self.assertIn("returns policy v3.3", out)
        self.assertIn("Stale check after re-validation: 0 stale", out)
        # The re-validated fix is reused for the same issue afterwards.
        self.assertIn("photo of the damage BEFORE", out)
        self.assertIn("Memory graph", out)
        self.assertIn("Timeline", out)
        self.assertIn("What-if", out)


if __name__ == "__main__":
    unittest.main()
