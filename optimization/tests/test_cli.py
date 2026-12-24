"""Unit tests for optimization/cli.py control plane (offline fakes only)."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

OPT_DIR = Path(__file__).resolve().parents[1]
if str(OPT_DIR) not in sys.path:
    sys.path.insert(0, str(OPT_DIR))
import cli  # noqa: E402
from lib import cycle, ledger  # noqa: E402


def mk_trace(task_id, split, passed, n=5, **kw):
    rows = []
    for i in range(n):
        row = {
            "task_id": task_id, "split": split, "pass": passed,
            "tokens": {"input": 70, "output": 20, "reasoning": 10},
            "wall_ms": 100, "static_overhead_tokens_estimate": 5, "failure_signatures": [],
        }
        row.update(kw)
        rows.append(row)
    return rows


class FakeRuntime:
    def __init__(self):
        self.events = []
        self.sandbox_n = 0
        self.run_n = 0

    def materialize_fixture(self, task_id, dest_dir):
        self.events.append(("fixture", task_id))
        Path(dest_dir).mkdir(parents=True, exist_ok=True)
        (Path(dest_dir) / "seed.txt").write_text("x")

    def provision_sandbox(self, repo, trial_id, fixture_dir=None):
        self.events.append(("provision", trial_id))
        self.sandbox_n += 1
        return SimpleNamespace(
            workdir="/tmp/fake-workdir-%d" % self.sandbox_n,
            board_dir="/tmp/fake-board-%d" % self.sandbox_n,
            board_root="/tmp/fake-board-root",
            fixture_dir=fixture_dir,
        )

    def run_headless(self, prompt, *, sandbox, timeout_s, model, session_id=None):
        self.events.append(("run", prompt, session_id))
        self.run_n += 1
        return SimpleNamespace(
            exit_code=0, timed_out=False, wall_ms=50,
            session_ids=["ses-%d" % self.run_n],
            stdout_path="/dev/null", stderr_path="/dev/null",
        )

    def verify_task(self, task_id, **kwargs):
        self.events.append(("verify", task_id))
        return {"pass": True, "checks": [{"name": "smoke", "ok": True, "evidence": ""}], "metrics": {"n": 1}}

    def capture_trial(self, sandbox, last_run, *, task_id=None, trial_index=None):
        self.events.append(("capture", task_id, trial_index))
        return {
            "tokens": {"input": 10, "output": 5, "reasoning": 1, "cached_read": 2, "cached_write": 0, "total": 16},
            "wall_ms": 50,
            "round_trips": 2,
            "static_overhead_tokens_estimate": 3,
            "tool_calls": {"read": {"calls": 1, "error": 0}},
            "failure_signatures": [],
        }

    def teardown_run(self, run_result, sandbox=None):
        self.events.append(("teardown",))

    def cleanup_sandbox(self, sandbox):
        self.events.append(("cleanup",))


class TestParsersAndLoading(unittest.TestCase):
    def test_parse_tiers_splits(self):
        self.assertEqual(cli.parse_tiers("1-3"), [1, 2, 3])
        self.assertEqual(cli.parse_tiers("2,4-5"), [2, 4, 5])
        self.assertIsNone(cli.parse_tiers("all"))
        for bad in ("0-2", "6", "x", "1-x", ""):
            if bad == "":
                continue
            with self.assertRaises(ValueError):
                cli.parse_tiers(bad)
        self.assertEqual(cli.parse_splits("dev,holdout"), ["dev", "heldout"])
        with self.assertRaises(ValueError):
            cli.parse_splits("train")

    def test_plan_turns_sessions(self):
        task = {"turns": [
            {"prompt": "a"},
            "b",
            {"prompt": "c", "session": "g1"},
            {"prompt": "d", "session": "g1"},
            {"prompt": "e", "session": "g2"},
            {"prompt": "f", "new_session": True},
        ]}
        turns = cli.plan_turns(task)
        self.assertEqual([t["new_session"] for t in turns], [True, False, True, False, True, True])
        self.assertEqual(cli.plan_turns({"prompt": "solo"})[0]["new_session"], True)

    def test_select_tasks(self):
        tasks = [
            {"id": "T1-D-01", "tier": 1, "split": "dev"},
            {"id": "T2-H-01", "tier": 2, "split": "heldout"},
            {"id": "T4-D-02", "tier": 4, "split": "dev"},
            {"id": "bad"},
        ]
        self.assertEqual([t["id"] for t in cli.select_tasks(tasks, tiers=[1, 2])], ["T1-D-01", "T2-H-01"])
        self.assertEqual([t["id"] for t in cli.select_tasks(tasks, splits=["heldout"])], ["T2-H-01"])
        self.assertEqual([t["id"] for t in cli.select_tasks(tasks, task_ids=["T4-D-02"])], ["T4-D-02"])

    def test_load_traces_from_dir_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "traces.jsonl").write_text(json.dumps({"task_id": "a"}) + "\nnot-json\n")
            with self.assertRaises(ValueError):
                cli.load_traces_from_dir(root)
            (root / "traces.jsonl").write_text(json.dumps({"task_id": "a"}) + "\n")
            self.assertEqual(cli.load_traces_from_dir(root)[0]["task_id"], "a")
            f = root / "one.json"
            f.write_text(json.dumps({"traces": [{"task_id": "b"}]}))
            self.assertEqual(cli.load_traces_from_dir(f)[0]["task_id"], "b")
            self.assertEqual(cli.load_traces_from_dir(root / "traces.jsonl")[0]["task_id"], "a")
            empty = root / "empty"
            empty.mkdir()
            self.assertEqual(cli.load_traces_from_dir(empty), [])
            with self.assertRaises(FileNotFoundError):
                cli.load_traces_from_dir(root / "nope")

    def test_missing_runtime_is_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            with self.assertRaises(cli.RuntimeUnavailable) as ctx:
                cli.import_runtime(repo)
            self.assertIn("harness/benchmark runtime unavailable", str(ctx.exception))
            err = io.StringIO()
            with redirect_stderr(err):
                code = cli.main(["trial", "--repo", str(repo), "--out", str(repo / "out"), "--trials", "1"])
            self.assertEqual(code, 2)
            self.assertIn("runtime unavailable", err.getvalue())


class TestBatchWithFakes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.out = self.root / "out"
        self.rt = FakeRuntime()
        self.tasks = [
            {"id": "T1-D-01", "tier": 1, "split": "dev", "prompt": "first",
             "turns": [{"prompt": "p1"}, {"prompt": "p2"}, {"prompt": "p3", "new_session": True}]},
            {"id": "T2-H-01", "tier": 2, "split": "heldout", "prompt": "held"},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_batch_turns_order_and_outputs(self):
        summary = cli.run_batch(
            self.repo, self.out, command="trial", trials=2, tiers=[1, 2],
            runtime=self.rt, tasks=self.tasks, run_tag="tag", progress=None,
            registry_path=str(self.repo / "registry.json"),
        )
        self.assertEqual(summary["trace_count"], 4)  # 2 tasks * 2 trials
        rows = [json.loads(x) for x in (self.out / "traces.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r["pass"] for r in rows))
        # turn session continuation: turn1 None -> ses-1, turn2 ses-1, turn3 new None
        task1 = rows[0]
        self.assertEqual([t["session_id_used"] for t in task1["turns"]], [None, "ses-1", None])
        self.assertEqual([t["new_session"] for t in task1["turns"]], [True, False, True])
        # ordering: fixture -> provision -> runs -> verify -> capture -> teardown -> cleanup
        ev = self.rt.events
        self.assertLess(ev.index(("verify", "T1-D-01")), ev.index(("capture", "T1-D-01", 1)))
        self.assertLess(ev.index(("capture", "T1-D-01", 1)), ev.index(("teardown",)))
        self.assertEqual(ev[-1], ("cleanup",))
        # first trial has 3 teardown calls, one per run
        self.assertEqual(sum(1 for e in ev if e[0] == "teardown"), 8)
        self.assertEqual(sum(1 for e in ev if e[0] == "cleanup"), 4)
        saved = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(saved["schema"], "optimization-summary-v1")
        self.assertEqual(saved["by_split"]["dev"]["n"], 2)
        self.assertEqual(saved["by_split"]["heldout"]["n"], 2)
        self.assertTrue((self.out / "summary.json").exists())
        self.assertFalse((self.out / "report.json").exists())

    def test_baseline_writes_report(self):
        summary = cli.run_batch(
            self.repo, self.out, command="baseline", trials=1, tiers=[1], splits=["dev"],
            runtime=self.rt, tasks=self.tasks, run_tag="b",
            registry_path=str(self.repo / "registry.json"),
        )
        self.assertTrue((self.out / "report.json").exists())
        self.assertEqual(summary["by_split"]["dev"]["n"], 1)

    def test_verify_exception_and_teardown_error_mark_pass_false(self):
        class BadVerify(FakeRuntime):
            def verify_task(self, task_id, **kwargs):
                raise RuntimeError("verify boom")
        rt = BadVerify()
        p = cli.run_trial(self.tasks[0], 1, repo_root=self.repo, runtime=rt, run_tag="x",
                          registry_path=self.repo / "registry.json")
        self.assertFalse(p["pass"])
        self.assertIn("error", p["verifier"])
        self.assertEqual(rt.events[-1], ("cleanup",))

        class BadTeardown(FakeRuntime):
            def teardown_run(self, run_result, sandbox=None):
                self.events.append(("teardown_error",))
                raise RuntimeError("td boom")
        rt2 = BadTeardown()
        p2 = cli.run_trial(self.tasks[1], 1, repo_root=self.repo, runtime=rt2, run_tag="x",
                           registry_path=self.repo / "registry.json")
        self.assertFalse(p2["pass"])
        self.assertIn("harness_teardown_error", p2["failure_signatures"])
        self.assertTrue(p2["teardown_errors"])

    def test_batch_survives_task_exception(self):
        class Exploding(FakeRuntime):
            def materialize_fixture(self, task_id, dest_dir):
                if task_id == "T2-H-01":
                    raise RuntimeError("fixture boom")
                return super().materialize_fixture(task_id, dest_dir)
        rt = Exploding()
        summary = cli.run_batch(
            self.repo, self.out, trials=1, tiers=[1, 2], runtime=rt, tasks=self.tasks,
            run_tag="e", registry_path=str(self.repo / "registry.json"),
        )
        self.assertEqual(summary["trace_count"], 2)
        rows = [json.loads(x) for x in (self.out / "traces.jsonl").read_text().splitlines()]
        bad = [r for r in rows if r["task_id"] == "T2-H-01"][0]
        self.assertFalse(bad["pass"])
        self.assertIn("harness_error", bad["failure_signatures"])


class TestCliCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_help_all_subcommands(self):
        parser = cli.build_parser()
        for sub in ("baseline", "trial", "gate", "compare", "harvest", "ledger-verify", "cycle-status", "cycle-check-lock"):
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
                parser.parse_args([sub, "--help"])
            self.assertEqual(ctx.exception.code, 0)
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            parser.parse_args(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("baseline", out.getvalue())

    def test_compare_command(self):
        base = self.root / "base"
        cand = self.root / "cand"
        base.mkdir()
        cand.mkdir()
        (base / "traces.jsonl").write_text("\n".join(json.dumps(r) for r in mk_trace("T1-D-01", "dev", False) + mk_trace("T1-H-01", "heldout", False)) + "\n")
        (cand / "traces.jsonl").write_text("\n".join(json.dumps(r) for r in mk_trace("T1-D-01", "dev", True) + mk_trace("T1-H-01", "heldout", True)) + "\n")
        code, out, err = self.run_cli(["compare", "--base-out", str(base), "--candidate-out", str(cand)])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["keep"])
        code2, _, _ = self.run_cli(["compare", "--base-out", str(cand), "--candidate-out", str(base)])
        self.assertEqual(code2, 1)

    def test_harvest_and_ledger_verify_commands(self):
        traces = self.root / "traces.jsonl"
        traces.write_text(json.dumps({"task_id": "T1-D-01", "failure_signatures": ["timeout"]}) + "\n")
        out = self.root / "harvested.json"
        code, stdout, err = self.run_cli(["harvest", "--traces", str(traces), "--out", str(out)])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(stdout)["count"], 1)
        self.assertTrue(out.exists())
        led = self.root / "ledger.jsonl"
        code, stdout, err = self.run_cli(["ledger-verify", "--ledger", str(led)])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(stdout)["ok"])

    def test_cycle_status_and_lock_commands(self):
        repo = self.root / "repo"
        (repo / "optimization").mkdir(parents=True)
        (repo / "optimization" / "MISSION.md").write_text("# M\n\n- [ ] CTRL-09 do it\n")
        (repo / "optimization" / "STATE.md").write_text("# S\n\n- Updated: t\n- Phase: phase0\n- Act: pre-act-I\n")
        code, out, err = self.run_cli(["cycle-status", "--repo", str(repo), "--out", "x"]) if False else (None, None, None)
        code, out, err = self.run_cli(["cycle-status", "--repo", str(repo)])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["next_item"]["id"], "CTRL-09")
        lock = self.root / "cycle.lock"
        code, out, err = self.run_cli(["cycle-check-lock", "--lock-path", str(lock)])
        self.assertEqual(code, 0, err)
        self.assertFalse(json.loads(out)["locked"])
        held = cycle.acquire_lock(lock, pid=1, owner="x")
        code, out, err = self.run_cli(["cycle-check-lock", "--lock-path", str(lock)])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["locked"])
        cycle.release_lock(lock, held["owner"])

    def test_gate_command_with_mocked_tier0(self):
        # CLI gate wiring: uses load_traces_from_dir and prints JSON verdict.
        base = self.root / "base"
        cand = self.root / "cand"
        base.mkdir()
        cand.mkdir()
        (base / "traces.jsonl").write_text("\n".join(json.dumps(r) for r in mk_trace("T1-D-01", "dev", False) + mk_trace("T1-H-01", "heldout", False)) + "\n")
        (cand / "traces.jsonl").write_text("\n".join(json.dumps(r) for r in mk_trace("T1-D-01", "dev", True) + mk_trace("T1-H-01", "heldout", True)) + "\n")
        from unittest import mock
        fake_result = {"keep": True, "tier0": [], "tier1": {"keep": True}}
        with mock.patch.object(cli.gate_mod, "run_gate", return_value=fake_result) as rg:
            code, out, err = self.run_cli([
                "gate", "--repo", str(self.root), "--base-ref", "a", "--candidate-ref", "b",
                "--base-out", str(base), "--candidate-out", str(cand), "--iteration", "3",
                "--hypothesis", "h", "--mission-id", "CTRL-08",
            ])
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["keep"])
        args, kwargs = rg.call_args
        self.assertEqual(kwargs["metadata"]["iteration"], 3)
        self.assertEqual(kwargs["metadata"]["mission_ids"], ["CTRL-08"])
        self.assertEqual(len(kwargs["base_traces"]), 10)


if __name__ == "__main__":
    unittest.main()
