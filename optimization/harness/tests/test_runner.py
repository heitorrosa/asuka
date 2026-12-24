"""Offline unit tests for the headless runner (POSIX + Windows branches)."""
from __future__ import annotations

import errno
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

import runner as runner_mod  # noqa: E402


class FakeSandbox:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.workdir = root / "work"
        self.logs_dir = root / "logs"
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(root / "home"),
            "MEMO_TOKEN": "sandbox-secret-token-value",
            "OPENCODE_DP": "1",
        }
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.pgids: list[int] = []
        self.processes: list = []

    def track_process(self, proc) -> None:
        self.processes.append(proc)
        self.track_pgid(int(proc.pid))

    def track_pgid(self, pgid: int) -> int:
        if int(pgid) not in self.pgids:
            self.pgids.append(int(pgid))
        return int(pgid)

    def untrack_pgid(self, pgid: int) -> None:
        if int(pgid) in self.pgids:
            self.pgids.remove(int(pgid))


class FakeProc:
    def __init__(self, pid: int = 4242, returncode: int | None = 0) -> None:
        self.pid = pid
        self.returncode = returncode
        self.wait_calls: list[float | None] = []
        self.wait_exc: Exception | None = None
        self.killed = False

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        if self.wait_exc is not None:
            exc = self.wait_exc
            self.wait_exc = None
            raise exc
        return int(self.returncode if self.returncode is not None else 0)

    def kill(self) -> None:
        self.killed = True

    def poll(self):
        return self.returncode


class RunnerTests(unittest.TestCase):
    def test_resolve_opencode_bin_precedence(self) -> None:
        self.assertEqual(
            runner_mod.resolve_opencode_bin({"OPENCODE_BIN": "/custom/opencode", "PATH": "/bin"}),
            "/custom/opencode",
        )
        with mock.patch("runner.Path.is_file", return_value=False), mock.patch(
            "runner.shutil.which", return_value="/opt/bin/opencode"
        ) as which:
            self.assertEqual(runner_mod.resolve_opencode_bin({"PATH": "/x:/y"}), "/opt/bin/opencode")
            which.assert_called_once_with("opencode", path="/x:/y")
        with mock.patch("runner.Path.is_file", return_value=False), mock.patch(
            "runner.shutil.which", return_value=None
        ):
            with self.assertRaises(FileNotFoundError):
                runner_mod.resolve_opencode_bin({"PATH": "/x"})

    def test_build_argv_exact_and_shell_false_inputs(self) -> None:
        argv = runner_mod.build_argv(
            "hello world",
            opencode_bin="/opt/opencode",
            model="opencode-go/deepseek-v4.1-flash",
            session_id="ses_abc",
            extra_args=["--foo", "bar"],
        )
        self.assertEqual(
            argv,
            [
                "/opt/opencode",
                "run",
                "--standalone",
                "--format",
                "json",
                "--model",
                "opencode-go/deepseek-v4.1-flash",
                "--session",
                "ses_abc",
                "--foo",
                "bar",
                "hello world",
            ],
        )
        self.assertEqual(argv[-1], "hello world")
        no_session = runner_mod.build_argv("p", opencode_bin="/opt/opencode")
        self.assertNotIn("--session", no_session)
        self.assertEqual(no_session[-1], "p")
        with self.assertRaises(ValueError):
            runner_mod.build_argv("", opencode_bin="/opt/opencode")

    def test_validate_cli_support_pass_and_missing_flags(self) -> None:
        help_stdout = (
            "Usage: opencode run [options]\n"
            "  --standalone  standalone\n"
            "  --format      output format\n"
            "  --model       model\n"
            "  --session     session id\n"
        )
        calls: list[tuple[list[str], dict]] = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if "--help" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=help_stdout, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="opencode v2.6.7\n", stderr="")

        out = runner_mod.validate_cli_support("/opt/opencode", run=fake_run)
        self.assertEqual(out["opencode_bin"], "/opt/opencode")
        self.assertEqual(out["version"], "opencode v2.6.7")
        self.assertTrue(all(out["flags"].values()))
        self.assertEqual(calls[0][0], ["/opt/opencode", "run", "--help"])
        self.assertEqual(calls[1][0], ["/opt/opencode", "--version"])
        for _, kwargs in calls:
            self.assertIs(kwargs["shell"], False)

        missing_help = help_stdout.replace("  --standalone  standalone\n", "")
        with self.assertRaises(RuntimeError) as ctx:
            runner_mod.validate_cli_support(
                "/opt/opencode",
                run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=missing_help, stderr=""),
            )
        self.assertIn("--standalone", str(ctx.exception))

        with self.assertRaises(RuntimeError):
            runner_mod.validate_cli_support(
                "/opt/opencode",
                run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom"),
            )

    def test_popen_start_kwargs_posix_and_windows(self) -> None:
        posix = runner_mod._popen_start_kwargs("posix")
        self.assertEqual(posix, {"start_new_session": True})
        nt = runner_mod._popen_start_kwargs("nt")
        self.assertIn("creationflags", nt)
        self.assertNotIn("start_new_session", nt)
        self.assertEqual(nt["creationflags"], int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)))

    def test_run_headless_normal_exit_records_and_does_not_kill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = FakeSandbox(Path(tmp))
            proc = FakeProc(pid=4242, returncode=0)
            captured: dict = {}

            def fake_popen(cmd, **kwargs):
                captured["cmd"] = cmd
                captured["kwargs"] = kwargs
                kwargs["stdout"].write(
                    b'{"type":"session","sessionID":"ses_stdout"}\n{"type":"text","text":"hi"}\n'
                )
                return proc

            with mock.patch.object(runner_mod.subprocess, "Popen", side_effect=fake_popen) as popen, \
                 mock.patch.object(runner_mod, "_terminate_process_tree") as terminate:
                res = runner_mod.run_headless(
                    "hello",
                    sandbox=sb,
                    timeout_s=12.5,
                    session_id="ses_given",
                )
                popen.assert_called_once()
                terminate.assert_not_called()

            self.assertEqual(
                captured["cmd"],
                [
                    runner_mod.resolve_opencode_bin(sb.env),
                    "run",
                    "--standalone",
                    "--format",
                    "json",
                    "--model",
                    runner_mod.DEFAULT_MODEL,
                    "--session",
                    "ses_given",
                    "hello",
                ],
            )
            kwargs = captured["kwargs"]
            self.assertEqual(kwargs["cwd"], str(sb.workdir))
            self.assertIs(kwargs["shell"], False)
            self.assertTrue(kwargs["start_new_session"])
            self.assertNotIn("creationflags", kwargs)
            self.assertEqual(kwargs["env"], sb.env)
            self.assertTrue(Path(res.stdout_path).is_file())
            self.assertTrue(Path(res.stderr_path).is_file())
            self.assertEqual(res.exit_code, 0)
            self.assertFalse(res.timed_out)
            self.assertIsInstance(res.wall_ms, int)
            self.assertGreaterEqual(res.wall_ms, 0)
            self.assertEqual(res.session_ids, ["ses_stdout", "ses_given"])
            self.assertEqual(res.pgid, 4242)
            self.assertEqual(res.cmd, captured["cmd"])
            self.assertEqual(proc.wait_calls, [12.5])
            self.assertEqual(sb.pgids, [4242])
            self.assertIn(proc, sb.processes)
            meta_path = Path(str(res.stdout_path) + ".meta.json")
            self.assertTrue(meta_path.is_file())
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta["argv"], captured["cmd"])
            self.assertEqual(meta["cwd"], str(sb.workdir))
            self.assertIn("MEMO_TOKEN", meta["env_diff_names"])
            self.assertIn("MEMO_TOKEN", meta["env_names"])
            self.assertIs(meta["shell"], False)
            self.assertEqual(meta["prompt_chars"], 5)
            meta_text = meta_path.read_text(encoding="utf-8")
            self.assertNotIn("sandbox-secret-token-value", meta_text)
            self.assertNotIn("sandbox-secret-token-value", json.dumps(res.to_dict()))

    def test_run_headless_windows_start_kwargs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = FakeSandbox(Path(tmp))
            proc = FakeProc(pid=5555, returncode=0)
            captured: dict = {}

            def fake_popen(cmd, **kwargs):
                captured["kwargs"] = kwargs
                kwargs["stdout"].write(b"")
                return proc

            with mock.patch.object(runner_mod, "_platform_name", return_value="nt"), \
                 mock.patch.object(runner_mod.subprocess, "Popen", side_effect=fake_popen):
                res = runner_mod.run_headless("hi", sandbox=sb, timeout_s=5)
            self.assertEqual(res.pgid, 5555)
            kwargs = captured["kwargs"]
            self.assertIn("creationflags", kwargs)
            self.assertNotIn("start_new_session", kwargs)
            self.assertEqual(kwargs["creationflags"], 0x00000200)

    def test_run_headless_timeout_kills_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = FakeSandbox(Path(tmp))
            proc = FakeProc(pid=7777, returncode=-15)
            proc.wait_exc = subprocess.TimeoutExpired(cmd=["x"], timeout=3.0)

            def fake_popen(cmd, **kwargs):
                kwargs["stdout"].write(b"")
                return proc

            with mock.patch.object(runner_mod.subprocess, "Popen", side_effect=fake_popen), \
                 mock.patch.object(runner_mod, "_terminate_process_tree") as terminate:
                res = runner_mod.run_headless("hi", sandbox=sb, timeout_s=3.0)
            self.assertTrue(res.timed_out)
            self.assertEqual(res.exit_code, -15)
            terminate.assert_called_once_with(proc, 7777)
            self.assertEqual(proc.wait_calls, [3.0])

    def test_terminate_process_tree_posix_and_windows_dispatch(self) -> None:
        proc = FakeProc(pid=111)
        with mock.patch.object(runner_mod, "_kill_pgid") as kill:
            runner_mod._terminate_process_tree(proc, 222, platform_name="posix")
            kill.assert_called_once_with(222, platform_name="posix")
            self.assertEqual(proc.wait_calls, [2.0])
        proc2 = FakeProc(pid=333)
        with mock.patch.object(runner_mod, "_kill_pgid") as kill:
            runner_mod._terminate_process_tree(proc2, 333, platform_name="nt")
            kill.assert_called_once_with(333, platform_name="nt")
            self.assertEqual(proc2.wait_calls, [2.0])

    def test_kill_pgid_posix_sigterm_sigkill_and_own_group_guard(self) -> None:
        with mock.patch.object(runner_mod.os, "getpgid", return_value=111), mock.patch.object(
            runner_mod.os, "killpg"
        ) as killpg:
            runner_mod._kill_pgid(111, grace_s=0.0, platform_name="posix")
            killpg.assert_not_called()
        with mock.patch.object(runner_mod.os, "getpgid", return_value=999), mock.patch.object(
            runner_mod.os, "killpg"
        ) as killpg:
            runner_mod._kill_pgid(222, grace_s=0.0, platform_name="posix")
            calls = [c.args for c in killpg.call_args_list]
            self.assertIn((222, signal.SIGTERM), calls)
            self.assertIn((222, signal.SIGKILL), calls)
        with mock.patch.object(runner_mod.os, "getpgid", return_value=999), mock.patch.object(
            runner_mod.os, "killpg", side_effect=ProcessLookupError
        ):
            runner_mod._kill_pgid(333, grace_s=0.0, platform_name="posix")  # no raise

    def test_kill_pgid_windows_taskkill(self) -> None:
        with mock.patch.object(runner_mod.subprocess, "run") as run_mock:
            runner_mod._kill_pgid(321, platform_name="nt")
            run_mock.assert_called_once()
            args, kwargs = run_mock.call_args
            self.assertEqual(args[0], ["taskkill", "/PID", "321", "/T", "/F"])
            self.assertIs(kwargs["shell"], False)
            self.assertIs(kwargs["check"], False)
            self.assertEqual(kwargs["timeout"], 10)
            self.assertIs(kwargs["stdout"], subprocess.DEVNULL)
            self.assertIs(kwargs["stderr"], subprocess.DEVNULL)

    def test_ensure_port_free_detects_owner_and_fails_closed(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        try:
            with self.assertRaises(runner_mod.PortBusyError) as ctx:
                runner_mod.ensure_port_free(port)
            exc = ctx.exception
            self.assertEqual(exc.port, port)
            self.assertTrue(exc.owner)
            self.assertNotEqual(exc.owner, "")
            if os.name != "nt":
                self.assertTrue("inode=" in exc.owner or "pid=" in exc.owner, exc.owner)
            self.assertIn(str(port), str(exc))
        finally:
            listener.close()
        runner_mod.ensure_port_free(port)
        # Free ephemeral port passes.
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
        probe.close()
        runner_mod.ensure_port_free(free_port)

    def test_windows_port_owner_netstat_parse(self) -> None:
        fake = subprocess.CompletedProcess(
            ["netstat"],
            0,
            stdout=(
                "Active Connections\n"
                "  TCP    127.0.0.1:8080    0.0.0.0:0    LISTENING    1234\n"
                "  TCP    127.0.0.1:9090    0.0.0.0:0    LISTENING    4321\n"
            ),
            stderr="",
        )
        with mock.patch.object(runner_mod.subprocess, "run", return_value=fake):
            self.assertEqual(runner_mod._proc_owner_windows(8080), "pid=1234")
            self.assertEqual(runner_mod._proc_owner_windows(1111), "")

    def test_teardown_run_kills_tracked_group_and_frees_port(self) -> None:
        server_code = (
            "import http.server, socketserver, sys\n"
            "port = int(sys.argv[1])\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        self.send_response(200); self.send_header('Content-Length','2'); self.end_headers(); self.wfile.write(b'OK')\n"
            "    def log_message(self, *a): pass\n"
            "class S(socketserver.TCPServer):\n"
            "    allow_reuse_address = True\n"
            "S(('127.0.0.1', port), H).serve_forever()\n"
        )
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", server_code, str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 5
            ready = False
            while time.monotonic() < deadline:
                try:
                    s = socket.create_connection(("127.0.0.1", port), timeout=0.5)
                    s.close()
                    ready = True
                    break
                except OSError:
                    time.sleep(0.05)
            self.assertTrue(ready, "test HTTP server did not start")
            with tempfile.TemporaryDirectory() as tmp:
                sb = FakeSandbox(Path(tmp))
                sb.pgids.append(proc.pid)
                rr = runner_mod.RunResult(
                    exit_code=None,
                    timed_out=False,
                    wall_ms=0,
                    stdout_path=str(Path(tmp) / "out"),
                    stderr_path=str(Path(tmp) / "err"),
                    session_ids=[],
                    cmd=["server"],
                    started_at="",
                    ended_at="",
                    pgid=proc.pid,
                )
                runner_mod.teardown_run(rr, port=port, sandbox=sb)
                self.assertIsNotNone(proc.wait(timeout=5))
                self.assertEqual(sb.pgids, [])
                runner_mod.ensure_port_free(port)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    def test_teardown_run_raises_if_port_still_bound(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        try:
            with self.assertRaises(runner_mod.PortBusyError):
                runner_mod.teardown_run(None, port=port)
        finally:
            listener.close()

    def test_teardown_port_started_by_sandbox_windows_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = FakeSandbox(Path(tmp))
            sb.pgids.append(555)
            with mock.patch.object(runner_mod, "_platform_name", return_value="nt"), \
                 mock.patch.object(runner_mod.subprocess, "run") as run_mock, \
                 mock.patch.object(runner_mod, "ensure_port_free") as check:
                runner_mod.teardown_port_started_by_sandbox(sb, port=8080)
            self.assertEqual(sb.pgids, [])
            run_mock.assert_called_once()
            self.assertEqual(run_mock.call_args[0][0], ["taskkill", "/PID", "555", "/T", "/F"])
            check.assert_called_once_with(8080)

    def test_extract_session_ids_json_and_regex_fallback(self) -> None:
        text = (
            '{"type":"event","info":{"sessionID":"ses_a"}}\n'
            '{"type":"x","sessionId":"ses_b","nested":[{"session_id":"ses_a"}]}\n'
            'not json ses_fallback\n'
        )
        self.assertEqual(runner_mod.extract_session_ids_from_text(text), ["ses_a", "ses_b"])
        self.assertEqual(
            runner_mod.extract_session_ids_from_text("no json sed_x ses_abc123 here"),
            ["ses_abc123"],
        )

    def test_process_escape_limits_documented(self) -> None:
        doc = (runner_mod.__doc__ or "").lower()
        self.assertIn("setsid", doc)
        self.assertIn("process group", doc)
        self.assertIn("ensure_port_free", doc)


if __name__ == "__main__":
    unittest.main()
