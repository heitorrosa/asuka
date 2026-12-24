"""Unit tests for optimization.lib.cycle (offline, stdlib only)."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import cycle  # noqa: E402


MISSION = """# Mission

- [x] CTRL-01 done item
- [ ] CTRL-02 first open item
- [ ] CTRL-03 second open item
"""

STATE = """# State

Updated: 2026-01-01
Phase: phase0
Act: pre-act-I

## Active hypotheses
- H1: try smaller prompt
- H2: cache responses
"""


class TestLocks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lock = Path(self.tmp.name) / "cycle.lock"

    def tearDown(self):
        self.tmp.cleanup()

    def test_acquire_release_and_busy(self):
        r = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="a")
        self.assertTrue(r["acquired"])
        self.assertTrue(self.lock.exists())
        busy = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="b")
        self.assertFalse(busy["acquired"])
        self.assertEqual(busy.get("pid"), os.getpid())
        # non-owner release must not remove
        self.assertFalse(cycle.release_lock(self.lock, "b"))
        self.assertTrue(self.lock.exists())
        self.assertTrue(cycle.release_lock(self.lock, r["owner"]))
        self.assertFalse(self.lock.exists())

    def test_stale_dead_pid_recovered(self):
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        self.lock.write_text(json.dumps({"pid": 9999999, "owner": "dead", "ts": 0, "owner_token": "x"}))
        r = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="new", stale_after_s=1, now=time.time())
        self.assertTrue(r["acquired"])
        self.assertTrue(r.get("recovered_stale"))
        self.assertEqual(r["owner"], "new")
        cycle.release_lock(self.lock, r["owner"])

    def test_age_stale_recovery(self):
        r = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="old", now=1000.0)
        self.assertTrue(r["acquired"])
        stale_status = cycle.lock_status(self.lock, stale_after_s=10, now=2000.0)
        self.assertTrue(stale_status.get("locked"))
        self.assertTrue(stale_status.get("stale"))
        r2 = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="new", stale_after_s=10, now=2000.0)
        self.assertTrue(r2["acquired"])
        self.assertTrue(r2.get("recovered_stale"))

    def test_concurrent_single_flight(self):
        results = []
        barrier = threading.Barrier(8)

        def worker(i):
            barrier.wait()
            r = cycle.acquire_lock(self.lock, pid=os.getpid(), owner="t%d" % i)
            results.append(r)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        acquired = [r for r in results if r.get("acquired")]
        self.assertEqual(len(acquired), 1)
        self.assertEqual(len([r for r in results if not r.get("acquired")]), 7)
        cycle.release_lock(self.lock, acquired[0]["owner"])


class TestCycleState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "optimization").mkdir()
        (self.repo / "optimization" / "MISSION.md").write_text(MISSION)
        (self.repo / "optimization" / "STATE.md").write_text(STATE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_control_state(self):
        st = cycle.read_control_state(self.repo)
        self.assertTrue(st["mission"]["present"])
        self.assertEqual(st["mission"]["checked"], ["CTRL-01"])
        self.assertEqual([u["id"] for u in st["mission"]["unchecked"]], ["CTRL-02", "CTRL-03"])
        self.assertEqual(st["state"]["updated"], "2026-01-01")
        self.assertEqual([h["id"] for h in st["state"]["hypotheses"]], ["H1", "H2"])
        self.assertEqual(st["next_item"]["id"], "CTRL-02")
        self.assertFalse(st["ledger"]["present"])

    def test_missing_files_state(self):
        empty = self.repo / "empty"
        empty.mkdir()
        st = cycle.read_control_state(empty)
        self.assertFalse(st["mission"]["present"])
        self.assertFalse(st["state"]["present"])
        self.assertIsNone(st["next_item"])

    def test_run_cycle_busy(self):
        lock = self.repo / "cycle.lock"
        held = cycle.acquire_lock(lock, pid=os.getpid(), owner="other")
        self.assertTrue(held["acquired"])
        called = []
        r = cycle.run_cycle(self.repo, lock_path=str(lock), callback=lambda ctx: called.append(ctx))
        self.assertEqual(r["outcome"], "busy-noop")
        self.assertEqual(called, [])
        cycle.release_lock(lock, held["owner"])

    def test_run_cycle_dry_run_and_callback(self):
        lock = self.repo / "cycle.lock"
        seen = []
        dry = cycle.run_cycle(self.repo, lock_path=str(lock), dry_run=True, callback=lambda ctx: seen.append(ctx))
        self.assertEqual(dry["outcome"], "dry-run")
        self.assertEqual(seen, [])
        self.assertFalse(lock.exists())
        r = cycle.run_cycle(self.repo, lock_path=str(lock), callback=lambda ctx: {"done": ctx["selected"]["id"]})
        self.assertIn(r["outcome"], ("ok", "dry-run", "completed"))
        self.assertEqual(seen, [])
        self.assertFalse(lock.exists())
        runs = self.repo / "optimization" / "cycle_runs.jsonl"
        self.assertTrue(runs.exists())
        rows = [json.loads(x) for x in runs.read_text().splitlines() if x.strip()]
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(rows[-1]["selected"]["id"], "CTRL-02")

    def test_run_cycle_exception_persists_and_releases(self):
        lock = self.repo / "cycle.lock"

        def boom(ctx):
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            cycle.run_cycle(self.repo, lock_path=str(lock), callback=boom)
        self.assertFalse(lock.exists())
        runs = self.repo / "optimization" / "cycle_runs.jsonl"
        rows = [json.loads(x) for x in runs.read_text().splitlines() if x.strip()]
        self.assertIn("error", rows[-1])

    def test_run_cycle_selects_hypothesis_when_mission_done(self):
        (self.repo / "optimization" / "MISSION.md").write_text("# Mission\n\n- [x] ALL-01 done\n")
        lock = self.repo / "cycle.lock"
        seen = []

        def cb(ctx):
            seen.append(ctx["selected"])
            return {"ok": True}

        r = cycle.run_cycle(self.repo, lock_path=str(lock), callback=cb)
        self.assertEqual(seen[0]["kind"], "hypothesis")
        self.assertEqual(seen[0]["id"], "H1")
        self.assertFalse(lock.exists())


if __name__ == "__main__":
    unittest.main()
