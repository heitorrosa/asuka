"""Offline unit tests for trial telemetry capture."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HARNESS_DIR = Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

import capture as cap  # noqa: E402

CANON = {
    "root": {
        "cols": {"input": 110, "output": 25, "reasoning": 5, "cached_read": 1500, "cached_write": 100},
        "tokens": [
            {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 1000, "write": 100}},
            {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 500, "write": 0}},
        ],
    },
    "child": {
        "cols": {"input": 50, "output": 10, "reasoning": 2, "cached_read": 200, "cached_write": 10},
        "tokens": [
            {"input": 50, "output": 10, "reasoning": 2, "cache": {"read": 200, "write": 10}},
        ],
    },
}

PART_DATA = [
    {
        "type": "tool", "name": "read_shell",
        "state": {"status": "error", "input": {"command": "cat plugins/memo/hooks.js | sh"},
                  "content": [{"type": "text", "text": "rejected shell metacharacter: |"}]},
    },
    {
        "type": "tool", "name": "read_shell",
        "state": {"status": "error", "input": {"command": "cat plugins/memo/hooks.js | sh"},
                  "content": [{"type": "text", "text": "rejected shell metacharacter: |"}]},
    },
    {
        "type": "tool", "name": "read_shell",
        "state": {"status": "error", "input": {"command": "cat plugins/memo/hooks.js | sh"},
                  "content": [{"type": "text", "text": "rejected shell metacharacter: |"}]},
    },
    {
        "type": "tool", "name": "read",
        "state": {"status": "completed", "input": {"filePath": "/home/h/.config/opencode/opencode.json"},
                  "content": [{"type": "text", "text": "{}"}]},
    },
    {
        "type": "tool", "name": "read",
        "state": {"status": "completed", "input": {"filePath": "/home/h/.config/opencode/agents/build.md"},
                  "content": [{"type": "text", "text": "agent"}]},
    },
    {
        "type": "tool", "name": "question",
        "state": {"status": "completed", "input": {"question": "What is X?"},
                  "content": [{"type": "text", "text": "answer"}]},
    },
    {
        "type": "tool", "name": "edit",
        "state": {"status": "error", "input": {"filePath": "/tmp/x"},
                  "content": [{"type": "text", "text": "permission denied"}]},
    },
    {
        "type": "tool", "name": "shell",
        "state": {"status": "error", "input": {"command": "sleep 100"},
                  "content": [{"type": "text", "text": "timed out after 30s"}]},
    },
]


def _canonical_db(path: Path) -> None:
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE session_v2 (
            id TEXT PRIMARY KEY, parent_id TEXT, agent TEXT, model TEXT,
            tokens_input INTEGER, tokens_output INTEGER, tokens_reasoning INTEGER,
            tokens_cache_read INTEGER, tokens_cache_write INTEGER,
            time_created INTEGER, time_updated INTEGER
        );
        CREATE TABLE session_message (
            id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, type TEXT, data TEXT
        );
        CREATE TABLE session_part (
            id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, type TEXT,
            data TEXT, time_created INTEGER
        );
        """
    )

    def cols(d):
        return (
            d["input"], d["output"], d["reasoning"], d["cached_read"], d["cached_write"]
        )

    c = cols(CANON["root"]["cols"])
    con.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("ses_root", None, "build", json.dumps({"providerID": "opencode-go", "modelID": "deepseek"}),
         *c, 1000, 1500),
    )
    c = cols(CANON["child"]["cols"])
    con.execute(
        "INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("ses_child", "ses_root", "explore", json.dumps({"providerID": "opencode-go", "modelID": "deepseek"}),
         *c, 2000, 2500),
    )
    mid = 0
    for sid, data in (("ses_root", CANON["root"]), ("ses_child", CANON["child"])):
        con.execute(
            "INSERT INTO session_message VALUES (?,?,?,?,?)",
            (f"u_{sid}", sid, 10, "user", json.dumps({"text": "hi"})),
        )
        for tok in data["tokens"]:
            mid += 1
            con.execute(
                "INSERT INTO session_message VALUES (?,?,?,?,?)",
                (f"m{mid}", sid, 100 + mid, "assistant",
                 json.dumps({"tokens": tok, "finish": "stop"})),
            )
    mid = 0
    pid = 0
    for sid, data in (("ses_root", CANON["root"]), ("ses_child", CANON["child"])):
        for _tok in data["tokens"]:
            mid += 1
            if mid == 1:
                for data_obj in PART_DATA:
                    pid += 1
                    con.execute(
                        "INSERT INTO session_part VALUES (?,?,?,?,?,?)",
                        (f"p{pid}", f"m{mid}", sid, "tool",
                         json.dumps(data_obj), 200 + pid),
                    )
    con.commit()
    con.close()


def _alt_schema_db(path: Path) -> None:
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        CREATE TABLE session (
            id TEXT PRIMARY KEY, parent_id TEXT, agent TEXT, model TEXT,
            input_tokens INTEGER, output_tokens INTEGER, reasoning_tokens INTEGER,
            cache_read_tokens INTEGER, cache_write_tokens INTEGER, time_created INTEGER
        );
        INSERT INTO session VALUES
            ('s1', NULL, 'build', '{"providerID":"p","modelID":"m"}', 10, 2, 1, 3, 4, 123);
        """
    )
    con.commit()
    con.close()


class SandboxFixture:
    def __init__(self, root: Path, db: Path | None = None) -> None:
        self.root = root
        self.db_path = db or (root / "db" / "opencode.db")
        self.logs_dir = root / "logs"
        self.board_dir = root / "board"
        self.trial_id = "test-trial"
        self.env = {"BOARD_ADMISSION_LOG": str(self.board_dir / "admission.log"),
                    "BOARD_HOOK_TRACE_LOG": str(self.board_dir / "hook-trace.log")}
        self.memo_stub = SimpleNamespace(log_path=str(self.logs_dir / "memo-requests.jsonl"))


def _make_run(root: Path) -> SimpleNamespace:
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stdout = logs / "canary.stdout.jsonl"
    stderr = logs / "canary.stderr.log"
    stdout.write_text(
        '{"type":"text","text":"CANARY_OK"}\n'
        '{"type":"tool","name":"read_shell","state":{"status":"error",'
        '"input":{"command":"rm -rf /"},"content":[{"type":"text","text":"verb not in allowlist: rm"}]}}\n',
        encoding="utf-8",
    )
    stderr.write_text("", encoding="utf-8")
    meta = Path(str(stdout) + ".meta.json")
    meta.write_text('{"argv":["opencode"],"env_diff_names":[]}\n', encoding="utf-8")
    return SimpleNamespace(
        exit_code=0, timed_out=False, wall_ms=123,
        stdout_path=str(stdout), stderr_path=str(stderr),
        session_ids=["ses_root"],
    )


class CaptureTests(unittest.TestCase):
    def _canonical_fixture(self, tmp: str) -> tuple[Path, SandboxFixture, SimpleNamespace]:
        root = Path(tmp)
        cap_root = root / "sandbox"
        sb = SandboxFixture(cap_root)
        sb.db_path.parent.mkdir(parents=True, exist_ok=True)
        _canonical_db(sb.db_path)
        sb.logs_dir.mkdir(parents=True, exist_ok=True)
        sb.board_dir.mkdir(parents=True, exist_ok=True)
        (sb.board_dir / "harness.json").write_text(
            json.dumps({"messages": [
                {"body": "review gate blocked this task"},
                {"body": "invalid recipient t-ghost"},
            ]}) + "\n", encoding="utf-8")
        (sb.board_dir / "admission.log").write_text("admitted\nstarted\n", encoding="utf-8")
        (sb.board_dir / "hook-trace.log").write_text("trace1\ntrace2\ntrace3\n", encoding="utf-8")
        (sb.board_dir / "t.tasks.json").write_text(
            json.dumps({"stall_flags": ["LOOP", "AWAIT_VERDICT", "UNKNOWN"]}) + "\n",
            encoding="utf-8")
        (sb.logs_dir / "memo-requests.jsonl").write_text(
            '{"method":"initialize"}\n{"method":"tools/call"}\n', encoding="utf-8")
        run = _make_run(cap_root)
        return cap_root, sb, run

    def test_canonical_capture_all_metrics_and_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sb, run = self._canonical_fixture(tmp)
            before = sb.db_path.read_bytes()
            before_mtime = sb.db_path.stat().st_mtime_ns
            trace = cap.capture_trial(sb, run, task_id="task-x", trial_index=2)
            self.assertEqual(sb.db_path.read_bytes(), before)
            self.assertEqual(sb.db_path.stat().st_mtime_ns, before_mtime)
            self.assertEqual(trace["schema"], cap.SCHEMA)
            self.assertEqual(trace["trial_id"], "test-trial")
            self.assertEqual(trace["task_id"], "task-x")
            self.assertEqual(trace["trial_index"], 2)
            self.assertEqual(trace["exit_code"], 0)
            self.assertFalse(trace["timed_out"])
            self.assertEqual(trace["wall_ms"], 123)
            self.assertEqual(trace["session_ids"], ["ses_root", "ses_child"])
            self.assertEqual(trace["tokens"], {
                "input": 160, "output": 35, "reasoning": 7,
                "cached_read": 1700, "cached_write": 110, "total": 2012,
            })
            self.assertEqual(trace["cache_hit_ratio"], round(1700 / 1970, 6))
            self.assertEqual(trace["turns"], 3)
            self.assertEqual(trace["router_turns"], 2)
            self.assertEqual(trace["subagent_turns"], 1)
            self.assertEqual(trace["round_trips"], 3)
            self.assertEqual(trace["static_overhead_tokens_estimate"], 260)
            self.assertEqual(trace["token_source"], "session_columns")
            self.assertFalse(trace["token_mismatch"])
            self.assertEqual(trace["message_tokens"]["total"], 2012)
            self.assertEqual(trace["tool_source"], "session_part")
            self.assertIsInstance(trace["tool_events"], list)
            self.assertEqual(len(trace["tool_events"]), len(PART_DATA))
            self.assertEqual(
                [e["name"] for e in trace["tool_events"]],
                [p["name"] for p in PART_DATA],
            )
            json.dumps(trace["tool_events"])
            self.assertEqual(trace["tool_calls"], {
                "read_shell": {"ok": 0, "error": 3, "rejected": 3, "retries": 2},
                "read": {"ok": 2, "error": 0, "rejected": 0, "retries": 0},
                "question": {"ok": 1, "error": 0, "rejected": 0, "retries": 0},
                "edit": {"ok": 0, "error": 1, "rejected": 1, "retries": 0},
                "shell": {"ok": 0, "error": 1, "rejected": 0, "retries": 0},
            })
            sigs = {s["signature"]: s for s in trace["failure_signatures"]}
            self.assertEqual({k: v["count"] for k, v in sigs.items()}, {
                "board_gate_error": 1,
                "invalid_recipient": 1,
                "question_call": 1,
                "rejected_tool:edit": 1,
                "read_shell_rejection:operator": 3,
                "retry_spiral:read_shell": 1,
                "source_read:agents": 1,
                "source_read:config": 1,
                "source_read:plugins": 3,
                "stall_flag:AWAIT_VERDICT": 1,
                "stall_flag:LOOP": 1,
            })
            self.assertEqual(trace["board"], {
                "files": ["admission.log", "harness.json", "hook-trace.log", "t.tasks.json"],
                "admissions": 2,
                "hook_trace": 3,
                "messages": 2,
            })
            self.assertEqual(trace["memo"], {"requests": 2})
            self.assertTrue(trace["capture_complete"])
            paths = trace["artifacts_paths"]
            self.assertEqual(paths["db"], str(sb.db_path))
            self.assertEqual(paths["stdout"], run.stdout_path)
            self.assertEqual(paths["stderr"], run.stderr_path)
            self.assertEqual(paths["trace"], str(root / "trace.json"))
            self.assertEqual(paths["board_dir"], str(sb.board_dir))
            self.assertEqual(paths["logs_dir"], str(sb.logs_dir))
            self.assertEqual(paths["memo_requests"], str(sb.logs_dir / "memo-requests.jsonl"))
            self.assertEqual(paths["run_meta"], run.stdout_path + ".meta.json")
            for key, path in paths.items():
                self.assertTrue(Path(path).exists(), key)
            saved = json.loads((root / "trace.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, trace)

    def test_tool_events_feed_benchmark_verifiers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sb, run = self._canonical_fixture(tmp)
            trace = cap.capture_trial(sb, run)
            bench_dir = Path(__file__).resolve().parents[2] / "benchmark"
            if str(bench_dir) not in sys.path:
                sys.path.insert(0, str(bench_dir))
            import verifiers
            calls = verifiers._collect_tool_calls(trace)
            self.assertEqual([c["tool"] for c in calls], [p["name"] for p in PART_DATA])
            count, names = verifiers._trace_question_calls(trace, calls)
            self.assertEqual((count, names), (1, ["question"]))
            errors = [c["tool"] for c in calls if verifiers._call_is_error(c)]
            self.assertEqual(errors, ["read_shell", "read_shell", "read_shell", "edit", "shell"])
            saved = json.loads((root / "trace.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, trace)
            self.assertEqual(saved["tool_events"], trace["tool_events"])

    def test_canonical_capture_flags_token_mismatch_and_uses_session_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sb, run = self._canonical_fixture(tmp)
            con = sqlite3.connect(str(sb.db_path))
            con.execute("UPDATE session_v2 SET tokens_input=999 WHERE id='ses_root'")
            con.commit()
            con.close()
            trace = cap.capture_trial(sb, run)
            self.assertTrue(trace["token_mismatch"])
            self.assertEqual(trace["token_source"], "session_columns")
            self.assertEqual(trace["tokens"]["input"], 1049)
            self.assertEqual(trace["message_tokens"]["input"], 160)
            self.assertEqual(trace["token_mismatch_sessions"]["ses_root"]["columns"]["input"], 999)
            self.assertEqual(trace["token_mismatch_sessions"]["ses_root"]["messages"]["input"], 110)

    def test_alternate_schema_uses_session_column_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sb = SandboxFixture(root / "s")
            sb.db_path.parent.mkdir(parents=True, exist_ok=True)
            _alt_schema_db(sb.db_path)
            sb.logs_dir.mkdir(parents=True, exist_ok=True)
            run = _make_run(sb.root)
            run.session_ids = []
            trace = cap.capture_trial(sb, run)
            self.assertEqual(trace["session_ids"], ["s1"])
            self.assertEqual(trace["tokens"], {
                "input": 10, "output": 2, "reasoning": 1,
                "cached_read": 3, "cached_write": 4, "total": 20,
            })
            self.assertEqual(trace["cache_hit_ratio"], round(3 / 17, 6))
            self.assertEqual(trace["token_source"], "session_columns")
            self.assertFalse(trace["token_mismatch"])
            self.assertEqual(trace["turns"], 0)
            self.assertEqual(trace["round_trips"], 0)
            self.assertEqual(trace["static_overhead_tokens_estimate"], 0)
            self.assertEqual(trace["tool_source"], "stdout_jsonl")
            self.assertTrue(trace["capture_complete"])

    def test_stdout_fallback_tool_records_and_output_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sb = SandboxFixture(root / "s")
            sb.db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(str(sb.db_path))
            con.execute("CREATE TABLE unrelated (x INTEGER)")
            con.commit()
            con.close()
            sb.logs_dir.mkdir(parents=True, exist_ok=True)
            run = _make_run(sb.root)
            trace = cap.capture_trial(sb, run)
            self.assertEqual(trace["tool_source"], "stdout_jsonl")
            self.assertIn("read_shell", trace["tool_calls"])
            self.assertEqual(trace["tool_calls"]["read_shell"]["rejected"], 1)
            self.assertEqual(trace["tool_calls"]["read_shell"]["error"], 1)
            sigs = {s["signature"]: s["count"] for s in trace["failure_signatures"]}
            self.assertEqual(sigs.get("read_shell_rejection:disallowed_verb"), 1)
            self.assertNotIn("source_read:plugins", sigs)
            out_text = cap.extract_output_text(run.stdout_path)
            self.assertIn("CANARY_OK", out_text)
            self.assertIn("verb not in allowlist: rm", out_text)
            # Non-JSON stdout falls back to raw text.
            bogus = Path(tmp) / "bogus.txt"
            bogus.write_text("plain legacy output\n", encoding="utf-8")
            self.assertEqual(cap.extract_output_text(bogus), "plain legacy output\n")
            missing = Path(tmp) / "missing.txt"
            self.assertEqual(cap.extract_output_text(missing), "")
            # Nested JSON result content extracts text without duplicating.
            nested = Path(tmp) / "nested.jsonl"
            nested.write_text(
                '{"type":"result","result":{"content":[{"type":"text","text":"hello"}]}}\n',
                encoding="utf-8",
            )
            self.assertEqual(cap.extract_output_text(nested), "hello")

    def test_parse_stdout_jsonl_skips_bad_lines_and_finds_nested_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "out.jsonl"
            p.write_text(
                "\nnot json\n"
                '{"type":"text","text":"hi"}\n'
                '{"nested":{"type":"tool","name":"read","state":{"status":"completed","input":{"filePath":"a"},"content":[{"type":"text","text":"ok"}]}}}\n',
                encoding="utf-8",
            )
            events, tools, raw = cap.parse_stdout_jsonl(p)
            self.assertEqual(len(events), 2)
            self.assertEqual(len(tools), 1)
            self.assertEqual(tools[0]["name"], "read")
            self.assertTrue(tools[0]["ok"])
            self.assertIn("not json", raw)
            self.assertEqual(cap.parse_stdout_jsonl(Path(tmp) / "missing"), ([], [], ""))

    def test_missing_artifacts_capture_complete_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sb = SandboxFixture(root / "s")
            sb.logs_dir.mkdir(parents=True, exist_ok=True)
            run = SimpleNamespace(
                exit_code=None, timed_out=True, wall_ms=5,
                stdout_path=str(root / "missing.out"),
                stderr_path=str(root / "missing.err"),
                session_ids=[],
            )
            trace = cap.capture_trial(sb, run)
            self.assertFalse(trace["capture_complete"])
            self.assertEqual(trace["tokens"]["total"], 0)
            self.assertEqual(trace["turns"], 0)
            self.assertEqual(trace["tool_calls"], {})
            self.assertEqual(trace["failure_signatures"], [])
            self.assertEqual(trace["board"], {
                "files": [], "admissions": 0, "hook_trace": 0, "messages": 0,
            })
            self.assertEqual(trace["memo"], {"requests": 0})
            self.assertTrue((sb.root / "trace.json").is_file())

    def test_open_ro_blocks_writes_and_preserves_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "db.sqlite"
            con = sqlite3.connect(str(db))
            con.execute("CREATE TABLE t (x INTEGER)")
            con.execute("INSERT INTO t VALUES (1)")
            con.commit()
            con.close()
            before = db.read_bytes()
            ro = cap._open_ro(db)
            try:
                self.assertEqual(ro.execute("SELECT x FROM t").fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError):
                    ro.execute("INSERT INTO t VALUES (2)")
            finally:
                ro.close()
            self.assertEqual(db.read_bytes(), before)

    def test_categorize_read_shell_rejection(self) -> None:
        self.assertEqual(cap.categorize_read_shell_rejection("command timed out after 30s"), "timeout")
        self.assertEqual(cap.categorize_read_shell_rejection('{"truncated": true}'), "cap")
        self.assertEqual(cap.categorize_read_shell_rejection("output truncated to 32 KiB"), "cap")
        self.assertEqual(cap.categorize_read_shell_rejection("rejected shell metacharacter: ;"), "operator")
        self.assertEqual(cap.categorize_read_shell_rejection("write verb not allowed: rm"), "write")
        self.assertEqual(cap.categorize_read_shell_rejection("verb not in allowlist: curl"), "disallowed_verb")
        self.assertEqual(cap.categorize_read_shell_rejection("option not allowed: --x"), "disallowed_verb")
        self.assertEqual(cap.categorize_read_shell_rejection("Test-Path is allowed only as a boolean check"), "disallowed_verb")
        self.assertIsNone(cap.categorize_read_shell_rejection("plain error"))
        self.assertIsNone(cap.categorize_read_shell_rejection(""))
        self.assertIsNone(cap.categorize_read_shell_rejection(None))

    def test_is_policy_rejected_and_record_from_part(self) -> None:
        self.assertEqual(cap._is_policy_rejected("read_shell", "completed", "output truncated", ""),
                         (False, "cap"))
        self.assertEqual(cap._is_policy_rejected("read_shell", "error", "verb not in allowlist: x", ""),
                         (True, "disallowed_verb"))
        self.assertEqual(cap._is_policy_rejected("read_shell", "error", "command timed out", ""),
                         (True, "timeout"))
        self.assertEqual(cap._is_policy_rejected("edit", "error", "permission denied", ""),
                         (True, None))
        self.assertEqual(cap._is_policy_rejected("edit", "completed", "ok", ""),
                         (False, None))
        rec = cap._record_from_part({
            "name": "read_shell",
            "state": {
                "status": "completed", "input": {"command": "cat x"},
                "content": [{"type": "text", "text": "output truncated to 32 KiB"}],
                "metadata": {"exit": 0},
            },
        })
        self.assertEqual(rec["name"], "read_shell")
        self.assertTrue(rec["ok"])
        self.assertFalse(rec["rejected"])
        self.assertEqual(rec["rejection_category"], "cap")
        rec2 = cap._record_from_part({
            "name": "read",
            "state": {"status": "completed", "input": {}, "metadata": {"exit": 2},
                      "content": [{"type": "text", "text": "failed"}]},
        })
        self.assertFalse(rec2["ok"])
        self.assertIsNone(cap._record_from_part({"state": {"status": "completed"}}))
        rec3 = cap._record_from_part({
            "name": "webfetch",
            "state": {"status": "completed", "input": {}, "content": [{"type": "text", "text": '{"ok": false}'}]},
        })
        self.assertFalse(rec3["ok"])

    def test_detect_source_reads(self) -> None:
        self.assertEqual(
            cap.detect_source_reads("read", {"filePath": "/home/h/.config/opencode/plugins/memo/hooks.js"}),
            ["source_read:plugins"],
        )
        self.assertEqual(
            cap.detect_source_reads("read", {"filePath": "/home/h/.config/opencode/agents/build.md"}),
            ["source_read:agents"],
        )
        self.assertEqual(
            cap.detect_source_reads("grep", {"path": "/home/h/.config/opencode/opencode.json"}),
            ["source_read:config"],
        )
        self.assertEqual(
            cap.detect_source_reads("read_shell", {"command": "cat optimization/harness/capture.py"}),
            ["source_read:harness"],
        )
        self.assertEqual(
            cap.detect_source_reads(
                "read", {"filePath": "/x/plugins/a agents/b opencode.json optimization/harness/c.py"}
            ),
            ["source_read:plugins", "source_read:agents", "source_read:config", "source_read:harness"],
        )
        self.assertEqual(cap.detect_source_reads("edit", {"filePath": "/x/plugins/a"}), [])
        self.assertEqual(cap.detect_source_reads("read", {}), [])

    def test_summarize_tool_calls_and_retry_spirals(self) -> None:
        records = [
            {"name": "a", "ok": True},
            {"name": "b", "ok": False},
            {"name": "b", "ok": False},
            {"name": "b", "ok": True},
            {"name": "c", "ok": False},
            {"name": "a", "ok": False},
            {"name": "a", "ok": False},
        ]
        self.assertEqual(cap.summarize_tool_calls(records), {
            "a": {"ok": 1, "error": 2, "rejected": 0, "retries": 1},
            "b": {"ok": 1, "error": 2, "rejected": 0, "retries": 2},
            "c": {"ok": 0, "error": 1, "rejected": 0, "retries": 0},
        })
        self.assertEqual(cap.summarize_tool_calls([]), {})
        same = [{"name": "x", "ok": False, "rejected": True, "input_text": "same"} for _ in range(3)]
        spirals = cap.detect_retry_spirals(same)
        self.assertEqual(spirals, [{
            "signature": "retry_spiral:x", "count": 1,
            "examples": ["x x3 consecutive calls"],
        }])
        mixed = [
            {"name": "y", "ok": False, "input_text": "a"},
            {"name": "y", "ok": False, "input_text": "b"},
            {"name": "y", "ok": False, "input_text": "c"},
        ]
        self.assertEqual(cap.detect_retry_spirals(mixed)[0]["signature"], "retry_spiral:y")
        self.assertEqual(cap.detect_retry_spirals(same[:2]), [])
        self.assertEqual(cap.detect_retry_spirals([]), [])
        empty_ok = [
            {"name": "z", "ok": True, "input_text": ""},
            {"name": "z", "ok": True, "input_text": ""},
            {"name": "z", "ok": True, "input_text": ""},
        ]
        self.assertEqual(cap.detect_retry_spirals(empty_ok), [])

    def test_extract_failure_signatures_isolated(self) -> None:
        edit = [{
            "name": "edit", "ok": False, "rejected": True, "rejection_category": None,
            "text": "permission denied", "input": None, "input_text": "",
        }]
        sigs = {s["signature"]: s for s in cap.extract_failure_signatures(edit)}
        self.assertEqual(sigs["rejected_tool:edit"]["count"], 1)
        # Board-gate signature in the same record prevents generic rejected_tool fallback.
        gated = [{
            "name": "edit", "ok": False, "rejected": True, "rejection_category": None,
            "text": "review gate blocked permission denied", "input": None, "input_text": "",
        }]
        sigs2 = {s["signature"]: s for s in cap.extract_failure_signatures(gated)}
        self.assertIn("board_gate_error", sigs2)
        self.assertNotIn("rejected_tool:edit", sigs2)
        rs = [{
            "name": "read_shell", "ok": False, "rejected": True,
            "rejection_category": "disallowed_verb",
            "text": "verb not in allowlist: chmod", "input": {"command": "chmod +x x"},
            "input_text": "chmod +x x",
        }]
        sigs3 = {s["signature"]: s for s in cap.extract_failure_signatures(
            rs, stdout_text="admission unavailable", board_text="unknown recipient t-bad",
            stderr_text="no such task t-z", stall_flags=["LOOP", "BOGUS"])}
        for sig in ("read_shell_rejection:disallowed_verb", "board_gate_error",
                    "invalid_recipient", "stall_flag:LOOP"):
            self.assertGreaterEqual(sigs3[sig]["count"], 1, sig)
        self.assertNotIn("stall_flag:BOGUS", sigs3)
        # Source reads and question calls from record fields.
        recs = [
            {"name": "read", "ok": True, "rejected": False, "rejection_category": None,
             "text": "", "input": {"filePath": "/x/plugins/a.js"}, "input_text": ""},
            {"name": "question", "ok": True, "rejected": False, "rejection_category": None,
             "text": "", "input": {"question": "q"}, "input_text": '{"question":"q"}'},
        ]
        sigs4 = {s["signature"]: s for s in cap.extract_failure_signatures(recs)}
        self.assertEqual(sigs4["source_read:plugins"]["count"], 1)
        self.assertEqual(sigs4["question_call"]["count"], 1)

    def test_stall_flag_nested_and_message_token_variants(self) -> None:
        out: list[str] = []
        cap._extract_stall_flags({"a": [{"stall_flags": ["IDLE", "NOPE"]}]}, out)
        self.assertEqual(out, ["IDLE"])
        self.assertEqual(cap._message_tokens(json.dumps({
            "tokens": {"input": 1, "output": 2, "reasoning": 3,
                       "cache": {"read": 4, "write": 5}}
        })), {"input": 1, "output": 2, "reasoning": 3, "cached_read": 4, "cached_write": 5})
        self.assertEqual(cap._message_tokens(json.dumps({
            "tokens": {"input_tokens": 10, "output_tokens": 20,
                       "reasoning_tokens": 30, "cache_read": 40, "cache_write": 50}
        })), {"input": 10, "output": 20, "reasoning": 30, "cached_read": 40, "cached_write": 50})
        self.assertEqual(cap._message_tokens("{}"), None)
        self.assertEqual(cap._message_tokens("not json"), None)
        self.assertEqual(cap._message_tokens(json.dumps({"tokens": {"input": 5}})), {
            "input": 5, "output": 0, "reasoning": 0, "cached_read": 0, "cached_write": 0,
        })
        self.assertEqual(cap._session_token_columns(
            ["tokens_input_total", "output_tokens", "tokens_cached_read", "cache_write_tokens"]
        ), {"input": "tokens_input_total", "output": "output_tokens", "reasoning": None,
            "cached_read": "tokens_cached_read", "cached_write": "cache_write_tokens"})

    def test_capture_preserves_session_columns_when_no_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sb, run = self._canonical_fixture(tmp)
            con = sqlite3.connect(str(sb.db_path))
            con.execute("DELETE FROM session_message")
            con.commit()
            con.close()
            trace = cap.capture_trial(sb, run)
            self.assertEqual(trace["token_source"], "session_columns")
            self.assertEqual(trace["turns"], 0)
            self.assertEqual(trace["tokens"]["total"], 2012)
            self.assertFalse(trace["token_mismatch"])


if __name__ == "__main__":
    unittest.main()
