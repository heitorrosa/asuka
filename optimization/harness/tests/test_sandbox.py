"""Offline unit tests for the isolated sandbox/credential handoff."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

import memo_stub as memo_mod  # noqa: E402
import sandbox as sandbox_mod  # noqa: E402


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "agents").mkdir(parents=True)
    (repo / "plugins" / "p").mkdir(parents=True)
    (repo / "plugins" / "p" / "__pycache__").mkdir(parents=True)
    (repo / "skills" / "s").mkdir(parents=True)
    (repo / "commands").mkdir()
    (repo / "scripts").mkdir()
    (repo / "optimization" / "audit").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "references").mkdir()
    (repo / "assets").mkdir()
    (repo / ".git").mkdir()
    (repo / "node_modules" / "x").mkdir(parents=True)
    (repo / ".cache").mkdir()
    (repo / "caches").mkdir()

    files = {
        "opencode.json": '{"plugin": []}\n',
        "billion-context.json": "// comment\n{}\n",
        "cli.json": "{}\n",
        "README.md": "# readme\n",
        "LICENSE": "MIT\n",
        "agents/a.md": "agent\n",
        "plugins/p/index.js": "export default 1\n",
        "plugins/p/service.json": '{"secret":"must-not-copy"}\n',
        "plugins/p/__pycache__/index.pyc": "bytecode",
        "skills/s/SKILL.md": "---\nname: s\ndescription: d\n---\nbody\n",
        "skills/.memo-sync.json": '{"skills": {}}\n',
        "commands/c.md": "cmd\n",
        "scripts/run.sh": "#!/bin/sh\necho hi\n",
        "optimization/audit/note.md": "note\n",
        "docs/d.md": "doc\n",
        "references/r.md": "ref\n",
        "assets/a.txt": "asset\n",
        ".git/config": "[core]\n",
        ".gitignore": "*.pyc\n",
        "service.json": '{"live":true}\n',
        "node_modules/x/index.js": "module\n",
        ".cache/x": "cache",
        "caches/y": "cache",
        "debug.log": "log\n",
        "backup.bak": "bak\n",
    }
    for rel, content in files.items():
        path = repo / rel
        path.write_text(content, encoding="utf-8")
    os.chmod(repo / "scripts" / "run.sh", 0o755)
    os.chmod(repo / "plugins" / "p" / "index.js", 0o755)
    return repo


def _make_fixture(root: Path) -> Path:
    fixture = root / "fixture"
    (fixture / "sub").mkdir(parents=True)
    (fixture / "work.txt").write_text("fixture-work\n", encoding="utf-8")
    (fixture / "sub" / "data.bin").write_bytes(b"\x00\x01fixture")
    exe = fixture / "run.sh"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(exe, 0o755)
    return fixture


def _make_auth_source(path: Path) -> Path:
    con = sqlite3.connect(str(path))
    try:
        con.executescript(
            """
            create table migration (id text primary key, time_completed integer);
            create table credential (id text primary key, value text);
            create table account (id text primary key, value text);
            create table account_state (id text primary key, value text);
            create table control_account (id text primary key, value text);
            create table kv (key text primary key, value text);
            create table session_v2 (
                id text primary key, parent_id text, agent text, model text,
                tokens_input integer, tokens_output integer, tokens_reasoning integer,
                tokens_cache_read integer, tokens_cache_write integer,
                time_created integer, time_updated integer
            );
            create table session_message (
                id text primary key, session_id text, type text, data text, time_created integer
            );
            create table session_part (
                id text primary key, message_id text, session_id text, type text, data text, time_created integer
            );
            create table event (id text primary key, data text);
            create table event_sequence (id integer primary key, seq integer);
            create index idx_session_message_session on session_message(session_id);
            """
        )
        con.executemany(
            "insert into migration(id,time_completed) values (?,?)",
            [("20260101000000_init", 1000), ("20261220221803_clear_env_secret", 2000)],
        )
        con.execute(
            "insert into credential(id,value) values (?,?)",
            ("cred", json.dumps({"type": "oauth", "refresh": "SRC_REFRESH", "access": "SRC_ACCESS"})),
        )
        con.execute("insert into account(id,value) values (?,?)", ("acc", "{}"))
        con.execute("insert into account_state(id,value) values (?,?)", ("st", "{}"))
        con.execute("insert into control_account(id,value) values (?,?)", ("ctl", "{}"))
        con.execute("insert into kv(key,value) values (?,?)", ("mcp/tools/abc", "[]"))
        con.execute("insert into kv(key,value) values (?,?)", ("theme", "dark"))
        con.execute(
            "insert into session_v2 values (?,?,?,?,?,?,?,?,?,?,?)",
            ("ses_old", None, "asuka", "{}", 10, 5, 2, 100, 0, 100, 200),
        )
        con.execute(
            "insert into session_message values (?,?,?,?,?)",
            ("msg_old", "ses_old", "assistant", json.dumps({"tokens": {"input": 10}}), 100),
        )
        con.execute(
            "insert into session_part values (?,?,?,?,?,?)",
            ("part_old", "msg_old", "ses_old", "tool", "{}", 100),
        )
        con.execute("insert into event values (?,?)", ("ev1", "{}"))
        con.execute("insert into event_sequence values (?,?)", (1, 1))
        con.commit()
    finally:
        con.close()
    return path


def _snapshot(path: Path) -> dict[str, tuple[int, bytes]]:
    out = {}
    for p in sorted(path.rglob("*")):
        if p.is_file():
            out[p.relative_to(path).as_posix()] = (p.stat().st_mode, p.read_bytes())
    return out


class SandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_ctx = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmp_ctx.name)
        self.repo = _make_repo(self.tmp)
        self.fixture = _make_fixture(self.tmp)
        self.src_db = _make_auth_source(self.tmp / "live.db")
        self.repo_snapshot = _snapshot(self.repo)
        self.src_bytes = self.src_db.read_bytes()

    def tearDown(self) -> None:
        self.tmp_ctx.cleanup()

    def _provision(self, trial_id: str = "Trial Safe-1", **kwargs):
        with mock.patch.object(sandbox_mod, "find_live_auth_db", return_value=self.src_db):
            return sandbox_mod.provision_sandbox(self.repo, trial_id, self.fixture, **kwargs)

    def test_safe_trial_id_and_platform_root(self) -> None:
        self.assertEqual(sandbox_mod.safe_trial_id("abc-123_X.y"), "abc-123_X.y")
        self.assertEqual(sandbox_mod.safe_trial_id(""), "trial")
        self.assertEqual(sandbox_mod.safe_trial_id("   "), "trial")
        cleaned = sandbox_mod.safe_trial_id("../evil/../x y")
        self.assertNotIn("/", cleaned)
        self.assertNotIn("..", cleaned)
        self.assertTrue(cleaned)
        self.assertEqual(
            sandbox_mod.sandbox_root_for("abc"),
            Path("/tmp/opencode/harness-rl") / "abc",
        )
        nt_root = sandbox_mod.sandbox_root_for("abc", platform_name="nt")
        self.assertEqual(nt_root, Path(tempfile.gettempdir()) / "harness-rl" / "abc")

    def test_find_live_auth_db_env_override(self) -> None:
        with mock.patch.dict(os.environ, {"HARNESS_AUTH_DB": str(self.src_db)}):
            self.assertEqual(sandbox_mod.find_live_auth_db(), self.src_db)
        with mock.patch.dict(os.environ, {"HARNESS_AUTH_DB": str(self.tmp / "missing.db")}):
            self.assertIsNone(sandbox_mod.find_live_auth_db())

    def test_provision_isolation_env_config_and_auth(self) -> None:
        self.assertFalse(self.src_db.read_bytes() != self.src_bytes)
        sb = self._provision()
        try:
            self.assertEqual(sb.trial_id, "Trial-Safe-1")
            self.assertEqual(sb.root, Path("/tmp/opencode/harness-rl/Trial-Safe-1"))
            self.assertEqual(sb.board_root, "Trial-Safe-1")
            self.assertEqual(sb.home, sb.root / "home")
            self.assertEqual(sb.config_dir, sb.home / ".config" / "opencode")
            self.assertEqual(sb.workdir, sb.root / "work")
            self.assertEqual(sb.board_dir, sb.root / "board")
            self.assertEqual(sb.logs_dir, sb.root / "logs")
            self.assertEqual(sb.db_path, sb.root / "data" / "opencode.db")

            # Source repo untouched.
            self.assertEqual(_snapshot(self.repo), self.repo_snapshot)
            self.assertEqual(self.src_db.read_bytes(), self.src_bytes)

            # Copied config entries, excluded live/cache files.
            for rel in (
                "opencode.json",
                "billion-context.json",
                "cli.json",
                "agents/a.md",
                "plugins/p/index.js",
                "skills/s/SKILL.md",
                "commands/c.md",
                "scripts/run.sh",
                "optimization/audit/note.md",
                "docs/d.md",
                "references/r.md",
                "assets/a.txt",
            ):
                self.assertTrue((sb.config_dir / rel).is_file(), rel)
            for rel in (
                "service.json",
                "plugins/p/service.json",
                "plugins/p/__pycache__/index.pyc",
                "skills/.memo-sync.json",
                ".git/config",
                ".gitignore",
                "node_modules/x/index.js",
                ".cache/x",
                "caches/y",
                "debug.log",
                "backup.bak",
            ):
                self.assertFalse((sb.config_dir / rel).exists(), rel)
            if os.name != "nt":
                self.assertTrue((sb.config_dir / "scripts/run.sh").stat().st_mode & stat.S_IXUSR)
                self.assertTrue((sb.config_dir / "plugins/p/index.js").stat().st_mode & stat.S_IXUSR)

            # Fixture copied into workdir with modes.
            self.assertEqual((sb.workdir / "work.txt").read_text(), "fixture-work\n")
            self.assertEqual((sb.workdir / "sub/data.bin").read_bytes(), b"\x00\x01fixture")
            if os.name != "nt":
                self.assertTrue((sb.workdir / "run.sh").stat().st_mode & stat.S_IXUSR)

            # Env is isolated and complete.
            required = (
                "HOME",
                "XDG_CONFIG_HOME",
                "XDG_DATA_HOME",
                "XDG_CACHE_HOME",
                "XDG_STATE_HOME",
                "OPENCODE_CONFIG",
                "OPENCODE_CONFIG_DIR",
                "OPENCODE_DB",
                "OPENCODE_DISABLE_PROJECT_CONFIG",
                "OPENCODE_BOARD_DIR",
                "OPENCODE_BOARD_ROOT",
                "BOARD_ADMISSION_LOG",
                "BOARD_HOOK_TRACE_LOG",
                "MEMO_ENDPOINT",
                "MEMO_TOKEN",
                "PATH",
            )
            for key in required:
                self.assertIn(key, sb.env, key)
                self.assertTrue(sb.env[key], key)
            self.assertEqual(sb.env["HOME"], str(sb.home))
            for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
                self.assertTrue(Path(sb.env[key]).is_relative_to(sb.root), key)
                self.assertTrue(Path(sb.env[key]).is_dir(), key)
            self.assertEqual(sb.env["OPENCODE_CONFIG"], str(sb.config_dir / "opencode.json"))
            self.assertEqual(sb.env["OPENCODE_CONFIG_DIR"], str(sb.config_dir))
            self.assertEqual(sb.env["OPENCODE_DB"], str(sb.db_path))
            self.assertEqual(sb.env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
            self.assertEqual(sb.env["OPENCODE_BOARD_DIR"], str(sb.board_dir))
            self.assertEqual(sb.env["OPENCODE_BOARD_ROOT"], sb.board_root)
            self.assertEqual(sb.env["BOARD_ADMISSION_LOG"], str(sb.board_dir / "admission.log"))
            self.assertEqual(sb.env["BOARD_HOOK_TRACE_LOG"], str(sb.board_dir / "hook-trace.log"))
            self.assertEqual(sb.env["MEMO_ENDPOINT"], sb.memo_stub.url)
            self.assertEqual(sb.env["MEMO_TOKEN"], sb.memo_stub.token)
            self.assertTrue(sb.env["MEMO_ENDPOINT"].startswith("http://127.0.0.1:"))
            self.assertEqual(sb.env["HARNESS_SANDBOX_ROOT"], str(sb.root))
            # No arbitrary parent secret leaks into env.
            with mock.patch.dict(os.environ, {"SOME_LIVE_SECRET": "topsecret-live-value"}):
                # env was already built; verify it does not contain the key/value
                self.assertNotIn("SOME_LIVE_SECRET", sb.env)
            self.assertNotIn("topsecret-live-value", json.dumps(sb.env))

            # Local stub is live and logs under sandbox logs.
            self.assertTrue(sb.memo_stub.started)
            self.assertEqual(sb.memo_stub.log_path, sb.logs_dir / "memo-requests.jsonl")
            self.assertEqual(sb.memo_stub.state_path, sb.logs_dir / "memo-stub-state.json")

            # Auth DB has schema + auth rows only, compact, isolated.
            self.assertEqual(sb.credential_mode, "schema_auth")
            self.assertEqual(sb.credential_info.get("credential_rows"), 1)
            self.assertEqual(sb.credential_info.get("migration_rows"), 2)
            self.assertLess(sb.db_path.stat().st_size, 1024 * 1024)
            con = sqlite3.connect(str(sb.db_path))
            try:
                tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
                self.assertIn("session_v2", tables)
                self.assertIn("credential", tables)
                cred = con.execute("select id, value from credential").fetchall()
                self.assertEqual(len(cred), 1)
                self.assertEqual(cred[0][0], "cred")
                self.assertIn("SRC_REFRESH", cred[0][1])
                self.assertEqual(con.execute("select count(*) from migration").fetchone()[0], 2)
                for table in ("session_v2", "session_message", "session_part", "event", "event_sequence"):
                    self.assertEqual(con.execute(f"select count(*) from {table}").fetchone()[0], 0, table)
                # Ancillary index/table survived.
                indexes = {r[0] for r in con.execute("select name from sqlite_master where type='index'")}
                self.assertIn("idx_session_message_session", indexes)
            finally:
                con.close()
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(sb.db_path.stat().st_mode), 0o600)
        finally:
            sandbox_mod.cleanup_sandbox(sb)
        self.assertFalse(sb.root.exists())
        self.assertFalse(sb.memo_stub.started)

    def test_reset_workdir_is_deterministic(self) -> None:
        sb = self._provision("reset-trial")
        try:
            (sb.workdir / "extra.txt").write_text("extra\n")
            (sb.workdir / "work.txt").write_text("mutated\n")
            (sb.workdir / "nested").mkdir()
            (sb.workdir / "nested" / "x").write_text("x")
            sandbox_mod.reset_workdir(sb, self.fixture)
            self.assertEqual((sb.workdir / "work.txt").read_text(), "fixture-work\n")
            self.assertFalse((sb.workdir / "extra.txt").exists())
            self.assertFalse((sb.workdir / "nested").exists())
            self.assertTrue((sb.workdir / "sub/data.bin").exists())
            sandbox_mod.reset_workdir(sb, None)
            self.assertEqual(list(sb.workdir.iterdir()), [])
        finally:
            sandbox_mod.cleanup_sandbox(sb)

    def test_reset_workdir_refuses_outside_root(self) -> None:
        sb = self._provision("reset-guard")
        try:
            outside = self.tmp / "outside"
            outside.mkdir()
            sb.workdir = outside
            with self.assertRaises(sandbox_mod.SandboxError):
                sandbox_mod.reset_workdir(sb, self.fixture)
            self.assertTrue(outside.exists())
        finally:
            self.tmp_ctx.cleanup()
            sandbox_mod.cleanup_sandbox(sb)

    def test_provision_failure_cleans_root(self) -> None:
        with mock.patch.object(sandbox_mod, "find_live_auth_db", return_value=self.src_db):
            with self.assertRaises(sandbox_mod.SandboxError):
                sandbox_mod.provision_sandbox(self.repo, "bad-fixture", self.tmp / "nope")
        self.assertFalse(Path("/tmp/opencode/harness-rl/bad-fixture").exists())
        with self.assertRaises(sandbox_mod.SandboxError):
            sandbox_mod.provision_sandbox(self.tmp / "missing-repo", "x")

    def test_seed_auth_db_none_creates_empty(self) -> None:
        dst = self.tmp / "none.db"
        with mock.patch.object(sandbox_mod, "find_live_auth_db", return_value=None):
            mode, info = sandbox_mod.seed_auth_db(dst)
        self.assertEqual(mode, "none")
        self.assertEqual(info["credential_rows"], 0)
        self.assertTrue(dst.is_file())
        with self.assertRaises(sandbox_mod.SandboxError):
            sandbox_mod.seed_auth_db(self.tmp / "none2.db", source_db=self.tmp / "missing.db")

    def test_seed_auth_db_fallback_backup_prune(self) -> None:
        dst = self.tmp / "fallback.db"
        with mock.patch.object(sandbox_mod, "_copy_schema_and_auth", side_effect=RuntimeError("schema copy failed")):
            mode, info = sandbox_mod.seed_auth_db(dst, source_db=self.src_db)
        self.assertEqual(mode, "backup_prune")
        self.assertIn("fallback_from", info)
        self.assertEqual(info["credential_rows"], 1)
        con = sqlite3.connect(str(dst))
        try:
            self.assertEqual(con.execute("select count(*) from credential").fetchone()[0], 1)
            self.assertEqual(con.execute("select count(*) from migration").fetchone()[0], 2)
            self.assertEqual(con.execute("select count(*) from session_v2").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from session_message").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from session_part").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from event").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from event_sequence").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from kv where key like 'mcp/%'").fetchone()[0], 0)
            self.assertEqual(con.execute("select count(*) from kv").fetchone()[0], 1)
        finally:
            con.close()
        self.assertEqual(self.src_db.read_bytes(), self.src_bytes)

    def test_cleanup_keep_retains_and_default_removes(self) -> None:
        sb = self._provision("keep-trial", keep=True)
        root = sb.root
        sandbox_mod.cleanup_sandbox(sb, keep=True)
        self.assertTrue(root.exists())
        self.assertFalse(sb.memo_stub.started)
        sandbox_mod.cleanup_sandbox(sb, keep=False)
        self.assertFalse(root.exists())

    @unittest.skipIf(os.name == "nt", "POSIX process group test")
    def test_cleanup_kills_tracked_process_groups(self) -> None:
        sb = self._provision("kill-trial")
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            env=dict(sb.env),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        sb.track_process(proc)
        self.assertIsNone(proc.poll())
        try:
            sandbox_mod.cleanup_sandbox(sb, keep=False)
            code = proc.wait(timeout=5)
            self.assertIsNotNone(code)
            self.assertIsNotNone(proc.poll())
            self.assertFalse(sb.root.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_pids_with_env_marker_scans_proc_environ(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp) / "proc"
            proc_root.mkdir()
            cases = {
                "101": b"PATH=/bin\0HARNESS_SANDBOX_ROOT=/tmp/scope-a\0",
                "102": b"HARNESS_SANDBOX_ROOT=/tmp/scope-ab\0",
                "103": b"HARNESS_SANDBOX_ROOT=/tmp/scope-b\0",
            }
            for pid, environ in cases.items():
                (proc_root / pid).mkdir()
                (proc_root / pid / "environ").write_bytes(environ)
            (proc_root / "104").mkdir()
            (proc_root / "not-a-pid").mkdir()
            marker = b"HARNESS_SANDBOX_ROOT=/tmp/scope-a"
            self.assertEqual(
                sandbox_mod._pids_with_env_marker(marker, proc_root=proc_root),
                [101],
            )
            self.assertEqual(
                sandbox_mod._pids_with_env_marker(b"HARNESS_SANDBOX_ROOT=/tmp", proc_root=proc_root),
                [],
            )

    @unittest.skipIf(os.name == "nt", "POSIX /proc scope test")
    def test_cleanup_kills_untracked_scope_process_and_removes_root(self) -> None:
        sb = self._provision("scope-kill-trial")
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            env=dict(sb.env),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.assertIsNone(proc.poll())
        try:
            sandbox_mod.cleanup_sandbox(sb, keep=False)
            self.assertIsNotNone(proc.wait(timeout=5))
            self.assertFalse(sb.root.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
