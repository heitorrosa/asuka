"""Unit tests for optimization.lib.stats (offline, stdlib only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import stats  # noqa: E402


def mk(task_id, split, passed, eff=100, wall=1000, overhead=10, sigs=None, **extra):
    trace = {
        "task_id": task_id,
        "split": split,
        "pass": passed,
        "tokens": {"input": eff - 30, "output": 20, "reasoning": 10},
        "wall_ms": wall,
        "static_overhead_tokens_estimate": overhead,
        "failure_signatures": list(sigs or []),
    }
    trace.update(extra)
    return trace


def batch(task_id, split, passed, n=5, **kw):
    return [mk(task_id, split, passed, **kw) for _ in range(n)]


class TestBasics(unittest.TestCase):
    def test_median_p90_mean(self):
        self.assertEqual(stats.median([1, 2, 3]), 2)
        self.assertEqual(stats.median([1, 2, 3, 4]), 2.5)
        self.assertEqual(stats.median([]), 0.0)
        self.assertEqual(stats.p90(list(range(1, 11))), 9)  # ceil(0.9*10)=9th -> 9
        self.assertEqual(stats.p90([5]), 5)
        self.assertEqual(stats.p90([]), 0.0)
        self.assertAlmostEqual(stats.mean([2, 4]), 3.0)

    def test_bootstrap_deterministic_and_shape(self):
        base = [100, 102, 98, 101, 99]
        cand = [80, 79, 82, 81, 78]
        r1 = stats.bootstrap_ci_delta(base, cand, samples=300, seed=7, statistic="median")
        r2 = stats.bootstrap_ci_delta(base, cand, samples=300, seed=7, statistic="median")
        self.assertEqual(r1, r2)
        self.assertLess(r1["delta"], 0)
        self.assertLessEqual(r1["ci_low"], r1["ci_high"])
        self.assertAlmostEqual(r1["base_stat"], 100.0)
        self.assertAlmostEqual(r1["cand_stat"], 80.0)
        empty = stats.bootstrap_ci_delta([], [], samples=10)
        self.assertEqual(empty["delta"], 0.0)

    def test_token_extraction_variants(self):
        t = {"tokens": {"input": 10, "output": 5, "reasoning": 2, "cached_read": 8}}
        self.assertEqual(stats.effective_tokens(t), 17)
        self.assertEqual(stats._tokens_of(t)["cached"], 8)
        t2 = {"token_usage": {"input_tokens": 4, "output_tokens": 3, "reasoning_tokens": 1}}
        self.assertEqual(stats.effective_tokens(t2), 8)
        self.assertEqual(stats.effective_tokens({}), 0)
        self.assertEqual(stats.trace_cache_ratio(t), 8 / 18)
        self.assertEqual(stats.trace_cache_ratio({"cache_hit_ratio": 0.5}), 0.5)

    def test_pass_and_split_inference(self):
        self.assertTrue(stats.trace_passed({"verifier": {"pass": True}}))
        self.assertTrue(stats.trace_passed({"passed": True}))
        self.assertFalse(stats.trace_passed({}))
        self.assertEqual(stats.split_of_trace({"task_id": "T1-H-01"}), "heldout")
        self.assertEqual(stats.split_of_trace({"split": "held-out"}), "heldout")
        self.assertEqual(stats.split_of_trace({"split": "dev"}), "dev")
        self.assertEqual(stats.split_of_trace({}), "dev")

    def test_summary_aggregates(self):
        traces = [
            mk("T1-D-01", "dev", True, sigs=[]),
            mk("T1-D-01", "dev", False, sigs=["timeout"], wall=3000,
               tool_calls={"shell": {"calls": 3, "error": 1, "rejected": 2, "retries": 1}}),
            mk("T1-H-01", "heldout", True),
        ]
        s = stats.summarize_traces(traces)
        self.assertEqual(s["n"], 3)
        self.assertEqual(s["passed"], 2)
        self.assertAlmostEqual(s["pass_rate"], 2 / 3)
        self.assertEqual(s["failure_signatures"], {"timeout": 1})
        self.assertEqual(s["tool_calls"]["error"], 1)
        self.assertEqual(s["tool_calls"]["rejected"], 2)
        self.assertEqual(s["tool_calls"]["retries"], 1)
        self.assertEqual(s["tool_calls"]["by_tool"]["shell"]["calls"], 3)
        self.assertEqual(s["wall_ms"]["max"], 3000)
        self.assertEqual(stats.summarize_traces([])["n"], 0)

    def test_group_by_split(self):
        traces = [mk("a", "dev", True), mk("b", "heldout", True), mk("c", "holdout", False)]
        g = stats.group_traces_by_split(traces)
        self.assertEqual(len(g["dev"]), 1)
        self.assertEqual(len(g["heldout"]), 2)


class TestCompare(unittest.TestCase):
    def test_keep_on_capability_gain(self):
        base = batch("T1-D-01", "dev", False) + batch("T1-H-01", "heldout", False)
        cand = batch("T1-D-01", "dev", True) + batch("T1-H-01", "heldout", True)
        r = stats.compare_traces(base, cand, min_trials=5)
        self.assertTrue(r["keep"], r["reason"])
        self.assertTrue(all(c["ok"] for c in r["checks"]))
        self.assertIn("pass_rate", r["deltas"]["bootstrap"])
        self.assertAlmostEqual(r["deltas"]["delta"]["dev"]["pass_rate"], 1.0)

    def test_keep_on_token_reduction(self):
        base = batch("T1-D-01", "dev", True, eff=100) + batch("T1-H-01", "heldout", True, eff=100)
        cand = batch("T1-D-01", "dev", True, eff=80) + batch("T1-H-01", "heldout", True, eff=80)
        r = stats.compare_traces(base, cand)
        self.assertTrue(r["keep"], r["reason"])
        pm = [c for c in r["checks"] if c["id"] == "primary_metric_improvement"][0]
        self.assertEqual(pm["detail"]["selected"], "effective_tokens_median")

    def test_revert_on_regression(self):
        base = batch("T1-D-01", "dev", True, eff=80) + batch("T1-H-01", "heldout", True, eff=80)
        cand = batch("T1-D-01", "dev", True, eff=120) + batch("T1-H-01", "heldout", True, eff=120)
        r = stats.compare_traces(base, cand)
        self.assertFalse(r["keep"])
        self.assertIn("primary_metric_improvement", r["reason"])

    def test_revert_on_static_overhead_regression(self):
        base = batch("T1-D-01", "dev", True, eff=100, overhead=10) + batch("T1-H-01", "heldout", True, eff=100, overhead=10)
        cand = batch("T1-D-01", "dev", True, eff=100, overhead=50) + batch("T1-H-01", "heldout", True, eff=100, overhead=50)
        r = stats.compare_traces(base, cand)
        self.assertFalse(r["keep"])
        check = [c for c in r["checks"] if c["id"] == "static_overhead_non_regression"][0]
        self.assertFalse(check["ok"])

    def test_revert_on_new_failure_signature_and_missing_trials(self):
        base = batch("T1-D-01", "dev", True) + batch("T1-H-01", "heldout", True)
        cand = batch("T1-D-01", "dev", True, sigs=["timeout"]) + batch("T1-H-01", "heldout", True)
        r = stats.compare_traces(base, cand)
        self.assertFalse(r["keep"])
        failed = {c["id"] for c in r["checks"] if not c["ok"]}
        self.assertIn("no_new_failure_signatures", failed)
        short = batch("T1-D-01", "dev", True, n=2) + batch("T1-H-01", "heldout", True, n=5)
        r2 = stats.compare_traces(batch("T1-D-01", "dev", True), short)
        self.assertIn("min_trials", {c["id"] for c in r2["checks"] if not c["ok"]})
        r3 = stats.compare_traces([mk("T1-D-01", "dev", True)], [mk("T1-D-01", "dev", True)])
        self.assertIn("splits_present", {c["id"] for c in r3["checks"] if not c["ok"]})

    def test_malformed_trace_tolerated(self):
        base = [{"task_id": "T1-D-01", "split": "dev", "pass": True}] * 5 + [{"task_id": "T1-H-01", "split": "heldout", "pass": True}] * 5
        cand = [{"task_id": "T1-D-01", "split": "dev", "pass": True, "tokens": "bad"}] * 5 + \
               [{"task_id": "T1-H-01", "split": "heldout", "pass": True}] * 5
        r = stats.compare_traces(base, cand, min_trials=5)
        self.assertIn("keep", r)


if __name__ == "__main__":
    unittest.main()
