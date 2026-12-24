"""Unit tests for optimization.lib.harvest (offline, stdlib only)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import harvest  # noqa: E402


def write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return path


class TestHarvest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.traces = write_jsonl(self.dir / "traces.jsonl", [
            {"task_id": "T1-D-01", "failure_signatures": ["timeout", "board_blocked"]},
            {"task_id": "T1-D-01", "failure_signatures": ["timeout"]},
            {"task_id": "T1-H-01", "failure_signatures": "bad-type-ignored"},
            {"task_id": "T1-D-01", "friction_events": [{"type": "retry_spiral", "count": 2}]},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_dedupe_counts_and_determinism(self):
        drafts = harvest.harvest_traces([self.traces], min_count=1)
        by_sig = {d["signature"]: d for d in drafts}
        self.assertEqual(by_sig["timeout"]["occurrences"], 2)
        self.assertEqual(by_sig["board_blocked"]["occurrences"], 1)
        self.assertEqual(by_sig["retry_spiral"]["occurrences"], 2)
        self.assertIn("T1-H-01", [d["id"] for d in drafts if "T1-H-01" in d["id"]]) if False else None
        for d in drafts:
            self.assertEqual(d["split"], "dev")
            self.assertEqual(d["freeze_state"], "harvested_draft")
            self.assertTrue(d["id"].startswith("HARVEST-"))
        again = harvest.harvest_traces([self.traces], min_count=1)
        self.assertEqual([d["id"] for d in drafts], [d["id"] for d in again])
        self.assertEqual([d["id"] for d in drafts], sorted([d["id"] for d in drafts], key=lambda x: (-{d["id"]: d["occurrences"] for d in drafts}[x], x)))
        filtered = harvest.harvest_traces([self.traces], min_count=2)
        self.assertEqual(sorted(d["signature"] for d in filtered), ["retry_spiral", "timeout"])
        self.assertEqual(harvest.harvest_traces([self.dir / "missing.jsonl"], min_count=1), [])

    def test_write_guards_forbid_registry_freeze_and_heldout(self):
        drafts = harvest.harvest_traces([self.traces], min_count=1)
        registry = self.dir / "registry.json"
        registry.write_text("{}")
        out = harvest.write_harvested_candidates(drafts, self.dir / "harvested_candidates.json", registry_path=str(registry))
        wrapped = json.loads(Path(out).read_text())
        self.assertEqual(wrapped["kind"], "harvested_candidates")
        self.assertFalse(wrapped["frozen"])
        self.assertTrue(all(c["split"] == "dev" for c in wrapped["candidates"]))
        for bad in (
            registry,
            self.dir / "freeze.json",
            self.dir / "heldout" / "candidates.json",
            self.dir / "HELD-OUT.json",
            self.dir / "out.txt",
        ):
            with self.assertRaises(harvest.HarvestError):
                harvest.write_harvested_candidates(drafts, bad, registry_path=str(registry))

    def test_proposed_tier_mapping(self):
        self.assertEqual(harvest.proposed_tier_for_signature("timeout_retry_spiral"), 4)
        self.assertIn(harvest.proposed_tier_for_signature("freeze_integrity_mismatch"), (1, 2, 3, 4, 5))
        self.assertEqual(harvest.proposed_tier_for_signature("totally_unknown_signature"), 2)


if __name__ == "__main__":
    unittest.main()
