"""Unit tests for optimization.lib.gate (offline, stdlib only)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import gate, ledger, stats  # noqa: E402


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"},
    )


def make_checkout(root, secret=False):
    root = Path(root)
    write(root / "opencode.json", json.dumps({
        "default_agent": "asuka",
        "agent": {
            "build": {"disable": True},
            "plan": {"disable": True},
            "explore": {"disable": True},
            "general": {},
        },
        "permission": {a: "deny" for a in gate.DENIED_ACTIONS},
    }))
    write(root / "agents" / "asuka.md", """---
mode: primary
permission:
  edit: deny
  write: deny
  patch: deny
  shell: deny
  webfetch: deny
  websearch: deny
  read: allow
  glob: allow
  grep: allow
  list: allow
  read_shell: allow
---
# Asuka
""")
    for name, allow, deny in (
        ("planner", ("read", "read_shell"), ("edit", "write", "patch", "shell", "subagent")),
        ("worker", ("edit", "shell"), ("subagent", "webfetch", "websearch", "session_*")),
        ("reviewer", ("read",), ("edit", "write", "patch", "shell", "external_directory", "subagent")),
        ("researcher", ("webfetch", "websearch"), ("edit", "write", "subagent")),
    ):
        perm_lines = "\n".join("  %s: allow" % a for a in allow) + "\n" + "\n".join("  %s: deny" % a for a in deny)
        write(root / "agents" / (name + ".md"), "---\nmode: subagent\npermission:\n%s\n---\n# %s\n" % (perm_lines, name))
    write(root / "plugins" / "read-shell" / "index.js", """
export const tool = { name: "read_shell" };
function prepareReadShell() { return true; }
""")
    write(root / "plugins" / "read-shell" / "allowlist.js", """
import { spawn as nodeSpawn } from 'node:child_process';
export const INPROC_VERBS = new Set(["ls", "cat", "head", "tail", "wc", "stat", "test"]);
export const WRITE_VERBS = ["rm", "mkdir", "touch", "chmod", "curl", "wget", "sed", "tee"];
export const SHELL_METACHARACTERS = ["&&", "||", "|", ";", ">", ">>", "<", "`", "$("];
export function run() { return nodeSpawn("ls", [], { shell: false }); }
""")
    write(root / "plugins" / "board" / "test" / "smoke.test.js", """
import test from 'node:test';
import assert from 'node:assert';
test('smoke', () => { assert.equal(1, 1); });
""")
    write(root / "scripts" / "check-doc-changes.py", "#!/usr/bin/env python3\nimport sys\nprint('ok')\n")
    write(root / "optimization" / "benchmark" / "freeze.py", "def verify_freeze(**kwargs):\n    return {'ok': True}\n")
    write(root / "optimization" / "benchmark" / "registry.json", '{"tasks": []}')
    if secret:
        write(root / ".env", "GITHUB_TOKEN=ghp_" + "a" * 24 + "\n")
    return root


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_checkout(Path(self.tmp.name) / "repo")

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_frontmatter(self):
        fm = gate.parse_frontmatter("---\nmode: subagent\npermission:\n  read: allow\n  edit: deny\n---\nbody")
        self.assertEqual(fm["mode"], "subagent")
        self.assertEqual(fm["permission"], {"read": "allow", "edit": "deny"})
        self.assertEqual(gate.parse_frontmatter("no frontmatter"), {})

    def test_config_agents_read_shell_hints_pass(self):
        for fn in (gate.check_opencode_config, gate.check_read_shell, gate.check_agents, gate.check_benchmark_hints):
            res = fn(self.root)
            self.assertTrue(res["ok"], (fn.__name__, res))

    def test_config_and_agents_failures(self):
        cfg = json.loads((self.root / "opencode.json").read_text())
        cfg["default_agent"] = "build"
        cfg["agent"]["explore"]["disable"] = False
        del cfg["agent"]["general"]
        (self.root / "opencode.json").write_text(json.dumps(cfg))
        self.assertFalse(gate.check_opencode_config(self.root)["ok"])
        self.assertFalse(gate.check_agents(self.root)["ok"])
        write(self.root / "agents" / "worker.md", "---\nmode: subagent\npermission:\n  edit: deny\n  shell: deny\n---\n")
        self.assertFalse(gate.check_agents(self.root)["ok"])

    def test_read_shell_failures(self):
        write(self.root / "plugins" / "read-shell" / "allowlist.js",
              "import { execSync } from 'node:child_process';\nconst INPROC_VERBS = new Set([\"rm\", \"ls\"]);\nspawn({shell:true});\n")
        res = gate.check_read_shell(self.root)
        self.assertFalse(res["ok"])
        text = " ".join(res["evidence"]["failures"])
        self.assertIn("shell:true", text)
        self.assertIn("forbidden API", text)
        self.assertIn("in-process verbs", text)

    def test_parse_node_counts_and_board_tests(self):
        out = "# tests 240\n# pass 239\n# fail 0\n"
        self.assertEqual(gate.parse_node_test_counts(out), {"tests": 240, "pass": 239, "fail": 0})
        out2 = "\u2139 tests 5\n\u2139 pass 4\n\u2139 fail 1\n"
        self.assertEqual(gate.parse_node_test_counts(out2), {"tests": 5, "pass": 4, "fail": 1})
        res = gate.check_board_tests(self.root, min_pass=1)
        self.assertTrue(res["ok"], res)

    def test_optimization_tests_check(self):
        res = gate.check_optimization_tests(self.root)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["evidence"]["ran"], 0)

    def test_freeze_check_pass_and_fail(self):
        res = gate.check_freeze(self.root)
        self.assertTrue(res["ok"], res)
        write(self.root / "optimization" / "benchmark" / "freeze.py", "def verify_freeze(**kwargs):\n    return {'ok': False}\n")
        self.assertFalse(gate.check_freeze(self.root)["ok"])

    def test_benchmark_hints_detects_token(self):
        write(self.root / "agents" / "worker.md", (self.root / "agents" / "worker.md").read_text() + "\nRun T1-D-01 please\n")
        res = gate.check_benchmark_hints(self.root)
        self.assertFalse(res["ok"])
        self.assertGreaterEqual(res["evidence"]["finding_count"], 1)

    def test_git_checks_doc_secrets_diff(self):
        repo = Path(self.tmp.name) / "gitrepo"
        make_checkout(repo)
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "base")
        base = git(repo, "rev-parse", "HEAD").stdout.strip()
        write(repo / "agents" / "worker.md", (repo / "agents" / "worker.md").read_text() + "\nclean change\n")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "cand")
        cand = git(repo, "rev-parse", "HEAD").stdout.strip()
        self.assertTrue(gate.check_doc_changes(repo, repo, base, cand)["ok"])
        self.assertTrue(gate.check_secrets_diff(repo, base, cand)["ok"])
        write(repo / ".env", "GITHUB_TOKEN=ghp_" + "b" * 24 + "\n")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "secret")
        cand2 = git(repo, "rev-parse", "HEAD").stdout.strip()
        res = gate.check_secrets_diff(repo, cand, cand2)
        self.assertFalse(res["ok"])
        self.assertTrue(res["evidence"]["findings"])

    def test_doc_missing_script(self):
        repo = Path(self.tmp.name) / "gitrepo2"
        make_checkout(repo)
        (repo / "scripts" / "check-doc-changes.py").unlink()
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "base")
        base = git(repo, "rev-parse", "HEAD").stdout.strip()
        res = gate.check_doc_changes(repo, repo, base, base)
        self.assertFalse(res["ok"])


def mk(task_id, split, passed, **kw):
    d = {"task_id": task_id, "split": split, "pass": passed, "tokens": {"input": 70, "output": 20, "reasoning": 10},
         "wall_ms": 100, "static_overhead_tokens_estimate": 5, "failure_signatures": []}
    d.update(kw)
    return d


def batch(task_id, split, passed, n=5, **kw):
    return [mk(task_id, split, passed, **kw) for _ in range(n)]


class TestRunGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        make_checkout(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        write(self.repo / "agents" / "worker.md", (self.repo / "agents" / "worker.md").read_text() + "\nchange\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "cand")
        self.cand = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        self.base_traces = batch("T1-D-01", "dev", False) + batch("T1-H-01", "heldout", False)
        self.cand_traces = batch("T1-D-01", "dev", True) + batch("T1-H-01", "heldout", True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_gate_keep_with_ledger(self):
        ledger_path = Path(self.tmp.name) / "ledger.jsonl"
        ok_tier0 = [{"id": "t", "name": "t", "ok": True, "evidence": {}}]
        with mock.patch.object(gate, "run_tier0", return_value=ok_tier0):
            res = gate.run_gate(
                self.repo, self.base, self.cand, registry_path=str(self.repo / "optimization/benchmark/registry.json"),
                base_traces=self.base_traces, cand_traces=self.cand_traces, ledger_path=str(ledger_path),
                metadata={"iteration": 1, "hypothesis": "improve", "mission_ids": ["CTRL-08"]},
            )
        self.assertTrue(res["keep"])
        self.assertIn("ledger", res)
        rows = ledger.read_ledger(ledger_path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["verdict"], "keep")
        self.assertEqual(rows[0]["iteration"], 1)
        self.assertEqual(rows[0]["target_files"], ["agents/worker.md"])
        self.assertEqual(len(rows[0]["diff_sha256"]), 64)
        self.assertEqual(rows[0]["tier0"], ok_tier0)
        self.assertNotIn("revert_guidance", res)

    def test_run_gate_tier0_failure_revert_no_ledger_write(self):
        ledger_path = Path(self.tmp.name) / "ledger.jsonl"
        bad = [{"id": "opencode-config", "name": "x", "ok": False, "evidence": {}}]
        with mock.patch.object(gate, "run_tier0", return_value=bad):
            res = gate.run_gate(
                self.repo, self.base, self.cand, registry_path="registry.json",
                base_traces=self.base_traces, cand_traces=self.cand_traces, ledger_path=str(ledger_path),
            )
        self.assertFalse(res["keep"])
        self.assertIsNone(res["tier1"])
        self.assertIn("revert_guidance", res)
        self.assertFalse(res["revert_guidance"]["executed"])
        rows = ledger.read_ledger(ledger_path)
        self.assertEqual(rows[0]["verdict"], "revert")

    def test_tier0_isolation_cleans_worktree(self):
        # Exercise the real isolated checkout path with patched checks that only look at files.
        def fake_checks(checkout, *a, **k):
            return {"id": "fake", "name": "fake", "ok": True, "evidence": {"checkout_exists": Path(checkout).exists()}}
        with mock.patch.object(gate, "check_opencode_config", side_effect=fake_checks), \
             mock.patch.object(gate, "check_read_shell", side_effect=lambda c: fake_checks(c)), \
             mock.patch.object(gate, "check_agents", side_effect=lambda c: fake_checks(c)), \
             mock.patch.object(gate, "check_board_tests", side_effect=lambda c: fake_checks(c)), \
             mock.patch.object(gate, "check_optimization_tests", side_effect=lambda c: fake_checks(c)), \
             mock.patch.object(gate, "check_doc_changes", side_effect=lambda *a: fake_checks(a[1])), \
             mock.patch.object(gate, "check_freeze", side_effect=lambda *a: fake_checks(a[0])), \
             mock.patch.object(gate, "check_secrets_diff", side_effect=lambda *a: {"id": "secrets-diff", "name": "x", "ok": True, "evidence": {}}), \
             mock.patch.object(gate, "check_benchmark_hints", side_effect=lambda c: fake_checks(c)):
            checks = gate.run_tier0(self.repo, self.base, self.cand, registry_path="r")
        self.assertEqual(len(checks), 9)
        self.assertTrue(all(c["ok"] for c in checks))
        listing = git(self.repo, "worktree", "list", "--porcelain").stdout
        self.assertNotIn("harness-t0-", listing)

    def test_revert_guidance_never_executes(self):
        guidance = gate.git_revert_candidate(self.repo, self.cand, base_ref=self.base)
        self.assertFalse(guidance["executed"])
        self.assertTrue(guidance["commands"])
        self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout.strip(), self.cand)


if __name__ == "__main__":
    unittest.main()
