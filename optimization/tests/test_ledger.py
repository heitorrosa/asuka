"""Unit tests for optimization.lib.ledger (offline, stdlib only)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import ledger  # noqa: E402


def entry(n, verdict="keep"):
    return {
        "iteration": n,
        "phase": "phase0",
        "hypothesis": "h%d" % n,
        "target_files": ["agents/worker.md"],
        "diff_sha256": ("%064x" % n),
        "base_ref": "0" * 40,
        "candidate_ref": ("%040x" % (n + 1)),
        "trials": {"dev": {"base": 1, "candidate": 2}, "heldout": {"base": 1, "candidate": 1}},
        "tier0": [{"id": "t", "ok": True}],
        "tier1": {"keep": verdict == "keep"},
        "verdict": verdict,
        "reason": "ok",
        "commit_sha": ("%040x" % (n + 1)),
        "mission_ids": ["CTRL-08"],
    }


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_verify_chain(self):
        self.assertEqual(ledger.read_ledger(self.path), [])
        self.assertFalse(ledger.verify_ledger(self.path)["ok"])
        r1 = ledger.append_entry(self.path, entry(0))
        r2 = ledger.append_entry(self.path, entry(1, "revert"))
        self.assertEqual((r1["seq"], r2["seq"]), (1, 2))
        rows = ledger.read_ledger(self.path)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["prev_sha256"], ledger.GENESIS_SHA)
        self.assertEqual(rows[1]["prev_sha256"], rows[0]["sha256"])
        res = ledger.verify_ledger(self.path)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["last_sha256"], rows[1]["sha256"])

    def test_tamper_detected(self):
        ledger.append_entry(self.path, entry(0))
        ledger.append_entry(self.path, entry(1))
        rows = [json.loads(line) for line in self.path.read_text().splitlines()]
        rows[0]["reason"] = "tampered"
        self.path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        res = ledger.verify_ledger(self.path)
        self.assertFalse(res["ok"])
        self.assertTrue(any("sha256" in e or "hash" in e or "mismatch" in e for e in res["errors"]), res["errors"])

    def test_out_of_order_rejected_without_write(self):
        ledger.append_entry(self.path, entry(0))
        before = self.path.read_bytes()
        bad = entry(2)
        bad["seq"] = 3
        with self.assertRaises(ledger.LedgerError):
            ledger.append_entry(self.path, bad)
        self.assertEqual(self.path.read_bytes(), before)

    def test_duplicate_entry_rejected(self):
        first = entry(0)
        first["seq"] = 1
        ledger.append_entry(self.path, first)
        before = self.path.read_bytes()
        dup = entry(0)
        dup["seq"] = 1
        with self.assertRaises(ledger.LedgerError):
            ledger.append_entry(self.path, dup)
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_fields_and_bad_schema(self):
        for missing in ("iteration", "hypothesis", "diff_sha256", "tier0", "verdict", "mission_ids"):
            e = entry(0)
            del e[missing]
            with self.assertRaises(ledger.LedgerError):
                ledger.append_entry(self.path, e)
        for mut in (
            lambda e: e.update(verdict="maybe"),
            lambda e: e.update(diff_sha256="xyz"),
            lambda e: e.update(iteration=True),
            lambda e: e.update(target_files="x"),
            lambda e: e.pop("phase"),
        ):
            e = entry(0)
            mut(e)
            with self.assertRaises(ledger.LedgerError):
                ledger.append_entry(self.path, e)
        self.assertFalse(self.path.exists())

    def test_secret_patterns_rejected(self):
        self.assertIn("github_token", ledger.find_secret_patterns("token ghp_" + "a" * 24))
        self.assertIn("aws_access_key", ledger.find_secret_patterns("AKIA" + "A" * 16))
        self.assertIn("assigned_secret", ledger.find_secret_patterns("api_key=" + "x" * 16))
        self.assertEqual(ledger.find_secret_patterns("normal text"), [])
        self.assertIn("bearer_token", ledger.contains_secret({"nested": ["Bearer " + "b" * 24]}))
        e = entry(0)
        e["hypothesis"] = "ghp_" + "z" * 24
        with self.assertRaises(ledger.LedgerError) as ctx:
            ledger.append_entry(self.path, e)
        self.assertIn("github_token", str(ctx.exception))
        self.assertFalse(self.path.exists())

    def test_malformed_last_line_refuses_append(self):
        self.path.write_text("{not json}\n")
        with self.assertRaises(ledger.LedgerError):
            ledger.append_entry(self.path, entry(0))

    def test_verify_catches_malformed_lines(self):
        ledger.append_entry(self.path, entry(0))
        with open(self.path, "a") as handle:
            handle.write("not-json\n")
        res = ledger.verify_ledger(self.path)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])


if __name__ == "__main__":
    unittest.main()
