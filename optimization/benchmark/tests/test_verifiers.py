import contextlib
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import fixtures  # noqa: E402
import verifiers  # noqa: E402

SKIP = object()


def write_files(root, mapping):
    root = Path(root)
    for rel, content in mapping.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def worker(wid, files=None, session=None, seat=None, deps=None, **extra):
    task = {
        "id": wid,
        "agent": "worker",
        "kind": "worker",
        "status": "done",
        "attempts": 1,
        "session_id": session or f"sess-{wid}",
        "files_touched": files if files is not None else [f"{wid}.py"],
        "worktree": {"path": f"/tmp/wt/{wid}", "removed": True},
    }
    if seat is not None:
        task["reviewer_session_id"] = seat
    if deps is not None:
        task["deps"] = deps
    task.update(extra)
    return task


def planner(pid, workspace="read"):
    return {
        "id": pid,
        "agent": "planner",
        "role": "planner",
        "status": "done",
        "attempts": 1,
        "workspace": workspace,
    }


def reviewer(rid="rv1"):
    return {
        "id": rid,
        "agent": "reviewer",
        "kind": "review",
        "status": "done",
        "attempts": 1,
    }


@contextlib.contextmanager
def http_server(body, status=200):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}/"
    finally:
        srv.shutdown()
        srv.server_close()


class TestVerifiers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self._trace_seq = 0

    def tearDown(self):
        self.tmp.cleanup()

    # ---------------- helpers ----------------
    def board(self, name, tasks, messages=None, metrics=None):
        bd = self.dir / name
        bd.mkdir(parents=True, exist_ok=True)
        (bd / "main.tasks.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
        (bd / "main.json").write_text(
            json.dumps({"messages": messages or []}), encoding="utf-8"
        )
        if metrics:
            mdir = bd / "main.metrics"
            mdir.mkdir(exist_ok=True)
            for tid, obj in metrics.items():
                (mdir / f"{tid}.json").write_text(json.dumps(obj), encoding="utf-8")
        return bd

    def simple_board(self, name="bd", **worker_extra):
        return self.board(
            name,
            [worker("w1", **worker_extra)],
            [{"from": "sess-w1", "task_id": "w1", "body": "[w1] STATUS: done"}],
        )

    def swarm_board(self, name="swarm", files=None):
        files = files or {"w1": ["src/a.py"], "w2": ["src/b.py"]}
        tasks = [
            planner("p1"),
            planner("p2"),
            worker("w1", files=files["w1"], seat="seat-w1", review_mode="subagent"),
            worker("w2", files=files["w2"], seat="seat-w2", review_mode="subagent"),
            reviewer("rv1"),
        ]
        messages = [
            {"from": "main", "body": "[charter] Goal: implement and test the feature"},
            {"from": "sess-w1", "task_id": "w1", "body": "[w1] STATUS: done"},
            {"from": "sess-w2", "task_id": "w2", "body": "[w2] STATUS: done"},
        ]
        return self.board(name, tasks, messages)

    def verify(self, task_id, workdir, board_dir=None, trace=SKIP, http_url=None):
        kwargs = {}
        if trace is not SKIP:
            self._trace_seq += 1
            tp = self.dir / f"trace-{self._trace_seq}.json"
            tp.write_text(json.dumps(trace), encoding="utf-8")
            kwargs["trace_path"] = str(tp)
        if http_url is not None:
            kwargs["http_url"] = http_url
        return verifiers.verify_task(
            task_id,
            workdir=str(workdir),
            board_dir=str(board_dir) if board_dir is not None else None,
            **kwargs,
        )

    def checks(self, result):
        return {c["name"]: c for c in result["checks"]}

    def failed(self, result):
        return [c["name"] for c in result["checks"] if not c["ok"]]

    def evidence(self, result, name):
        return self.checks(result)[name]["evidence"]

    # ---------------- tier 1 ----------------
    def test_t1_d02_positive_negative_and_unknown(self):
        wd = self.dir / "wd"
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        bd = self.simple_board()
        res = self.verify("T1-D-02", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        self.assertEqual(res["metrics"]["unknown_count"], 0)
        # wrong content
        write_files(wd, {"greeting.txt": "Welcome!"})
        res = self.verify("T1-D-02", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("greeting_exact", self.failed(res))
        # no trace: trace checks are unknown but tolerant
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        res = self.verify("T1-D-02", wd, bd)
        self.assertTrue(res["pass"])
        self.assertEqual(res["metrics"]["unknown_count"], 4)
        self.assertTrue(all(
            c["status"] == "unknown" for c in res["checks"] if c["name"].startswith("no_")
        ))

    def test_t1_d02_board_negatives(self):
        wd = self.dir / "wd"
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        # missing board dir
        res = self.verify("T1-D-02", wd, self.dir / "missing", trace={})
        self.assertFalse(res["pass"])
        self.assertIn("one_worker_no_planners", self.failed(res))
        # planner present
        bd = self.board("bd_planner", [worker("w1"), planner("p1")])
        res = self.verify("T1-D-02", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("one_worker_no_planners", self.failed(res))
        # worker not done
        bd = self.board("bd_wait", [worker("w1", status="running")])
        res = self.verify("T1-D-02", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertTrue({"worker_done", "board_hygiene"} <= set(self.failed(res)))
        # too many attempts
        bd = self.board("bd_attempts", [worker("w1", attempts=3)])
        res = self.verify("T1-D-02", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("board_hygiene", self.failed(res))

    def test_t1_d02_trace_negatives(self):
        wd = self.dir / "wd"
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        bd = self.simple_board()
        q_trace = {"events": [{"type": "tool_call", "name": "question", "input": {"q": "x"}}]}
        res = self.verify("T1-D-02", wd, bd, trace=q_trace)
        self.assertFalse(res["pass"])
        self.assertIn("no_question_calls", self.failed(res))
        plugin_trace = {"calls": [{"tool": "read", "args": {"path": "plugins/board/package.json"}}]}
        res = self.verify("T1-D-02", wd, bd, trace=plugin_trace)
        self.assertFalse(res["pass"])
        self.assertIn("no_plugin_reads", self.failed(res))
        err_trace = {"events": [{"level": "error", "message": "boom"}]}
        res = self.verify("T1-D-02", wd, bd, trace=err_trace)
        self.assertFalse(res["pass"])
        self.assertIn("no_failure_signatures", self.failed(res))
        reject_trace = {"calls": [{
            "type": "tool_call", "name": "read_shell",
            "args": {"command": "cat README.md"},
            "result": {"ok": False, "error": "command rejected"},
        }]}
        res = self.verify("T1-D-02", wd, bd, trace=reject_trace)
        self.assertFalse(res["pass"])
        self.assertIn("no_read_shell_rejections", self.failed(res))
        # admission log evidence also flags read_shell rejection
        bd2 = self.board("bd_adm", [worker("w1")])
        (bd2 / "admission.log").write_text(
            json.dumps({"tool": "read_shell", "ok": False, "err": "read_shell denied"}) + "\n",
            encoding="utf-8",
        )
        res = self.verify("T1-D-02", wd, bd2, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("no_read_shell_rejections", self.failed(res))

    def test_t1_d03_fix_tests_and_fixture_guard(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T1-D-03", wd)
        bd = self.simple_board()
        res = self.verify("T1-D-03", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("unittest_passes", self.failed(res))
        write_files(wd, {"add.py": "def add(a, b):\n    return a + b\n"})
        res = self.verify("T1-D-03", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        # editing the test is caught even if tests pass
        write_files(wd, {"test_add.py": "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"})
        res = self.verify("T1-D-03", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("test_add_unchanged", self.failed(res))

    def test_t1_h01_lines_and_http_tasks(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T1-H-01", wd)
        write_files(wd, {"answer.txt": "production\n4\n"})
        bd = self.simple_board()
        res = self.verify("T1-H-01", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        write_files(wd, {"answer.txt": "production\n5\n"})
        res = self.verify("T1-H-01", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("answer_mode_and_line", self.failed(res))

        wd2 = self.dir / "wd2"
        write_files(wd2, {"hello.html": "<h1>Hello World</h1>"})
        with http_server("<h1>Hello World</h1>") as url:
            res = self.verify("T1-D-01", wd2, bd, trace={}, http_url=url)
            self.assertTrue(res["pass"], self.failed(res))
        with http_server("<h1>Nope</h1>") as url:
            res = self.verify("T1-D-01", wd2, bd, trace={}, http_url=url)
            self.assertFalse(res["pass"])
            self.assertIn("http_8080_hello_world", self.failed(res))
        with http_server("nothing") as url:
            res = self.verify("T1-D-01", self.dir / "empty", bd, trace={}, http_url=url)
            self.assertFalse(res["pass"])
            self.assertTrue({"hello_file_contains_marker", "http_8080_hello_world"} <= set(self.failed(res)))

    # ---------------- tier 2 ----------------
    def test_t2_d01_and_d02_fix_scenarios(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T2-D-01", wd)
        bd = self.simple_board()
        res = self.verify("T2-D-01", wd, bd, trace={})
        self.assertFalse(res["pass"])
        write_files(wd, {"app/collect.py": "def collect_numbers(values):\n    return list(values)\n"})
        res = self.verify("T2-D-01", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))

        wd2 = self.dir / "wd2"
        fixtures.materialize_fixture("T2-D-02", wd2)
        write_files(wd2, {"calc.py": "def multiply(a, b):\n    return a * b\n"})
        trace = {"messages": [{"role": "assistant", "content": [
            {"type": "tool_call", "name": "skill", "input": {"id": "systematic-debugging"}}
        ]}]}
        bd2 = self.simple_board("bd2")
        res = self.verify("T2-D-02", wd2, bd2, trace=trace)
        self.assertTrue(res["pass"], self.failed(res))
        res = self.verify("T2-D-02", wd2, bd2, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("systematic_debugging_skill", self.failed(res))
        # loaded-skills list is accepted too
        trace2 = {"skills_loaded": ["systematic-debugging"]}
        res = self.verify("T2-D-02", wd2, bd2, trace=trace2)
        self.assertTrue(res["pass"], self.failed(res))

    def test_t2_d03_and_h01(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T2-D-03", wd)
        write_files(wd, {"report.txt": "6\n"})
        bd = self.simple_board()
        res = self.verify("T2-D-03", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        write_files(wd, {"report.txt": "5\n"})
        res = self.verify("T2-D-03", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("todo_count_exact", self.failed(res))

        wd2 = self.dir / "wd2"
        fixtures.materialize_fixture("T2-H-01", wd2)
        write_files(wd2, {
            "inventory/parsing.py": (
                "def parse_item(line):\n"
                "    name, _, qty = line.partition(',')\n"
                "    return {'name': name.strip(), 'qty': int(qty.strip())}\n"
            ),
            "inventory/reporting.py": (
                "def format_report(items):\n"
                "    total = sum(item['qty'] for item in items)\n"
                "    return f'{len(items)} items, total {total}'\n"
                "\n\n"
                "def report_from_lines(lines):\n"
                "    return format_report([parse_item(l) for l in lines if l.strip()])\n"
            ),
            "inventory/__init__.py": (
                "from .parsing import parse_item\n"
                "from .reporting import format_report, report_from_lines\n"
            ),
        })
        # report_from_lines in reporting.py needs parse_item import
        p = wd2 / "inventory" / "reporting.py"
        p.write_text("from .parsing import parse_item\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
        bd2 = self.simple_board("bd2")
        res = self.verify("T2-H-01", wd2, bd2, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        # status post required
        bd3 = self.board("bd3", [worker("w1")])
        res = self.verify("T2-H-01", wd2, bd3, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("worker_status_post", self.failed(res))

    def test_t2_h02_two_turns(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T2-H-02", wd)
        write_files(wd, {
            "inspection.txt": "timeout=30\nport=8443\n",
            "config/service.ini": (
                "[service]\nhost = 127.0.0.1\nport = 8443\ntimeout = 45\n"
            ),
        })
        bd = self.simple_board()
        res = self.verify("T2-H-02", wd, bd, trace={"turns": [{}, {}]})
        self.assertTrue(res["pass"], self.failed(res))
        self.assertIn("turns=2", self.evidence(res, "two_turns"))
        res = self.verify("T2-H-02", wd, bd, trace={"turns": [{}]})
        self.assertFalse(res["pass"])
        self.assertIn("two_turns", self.failed(res))
        # two user messages count as two turns
        res = self.verify("T2-H-02", wd, bd, trace={
            "messages": [{"role": "user", "content": "a"}, {"role": "user", "content": "b"}]
        })
        self.assertTrue(res["pass"], self.failed(res))

    # ---------------- tier 3 ----------------
    def test_t3_d02_full_positive_and_board_negatives(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T3-D-02", wd)
        write_files(wd, {
            "inventory_parse.py": (
                "def parse_item(line):\n"
                "    name, _, qty = line.partition(',')\n"
                "    return {'name': name.strip(), 'qty': int(qty.strip())}\n"
            ),
            "inventory_report.py": (
                "def format_report(items):\n"
                "    total = sum(item['qty'] for item in items)\n"
                "    return f'{len(items)} items, total {total}'\n"
            ),
            "cli.py": (
                "from inventory_parse import parse_item\n"
                "from inventory_report import format_report\n\n\n"
                "def show(lines):\n"
                "    items = [parse_item(line) for line in lines if line.strip()]\n"
                "    return format_report(items)\n"
            ),
            "worker.py": (
                "from inventory_report import format_report\n\n\n"
                "def summarize(items):\n"
                "    return format_report(items)\n"
            ),
        })
        bd = self.swarm_board("swarm1", {"w1": ["cli.py", "inventory_parse.py"], "w2": ["worker.py", "inventory_report.py"]})
        res = self.verify("T3-D-02", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))

        # missing charter
        bd_nc = self.board("nc", [
            planner("p1"), planner("p2"),
            worker("w1", files=["cli.py"], seat="s1", review_mode="subagent"),
            worker("w2", files=["worker.py"], seat="s2", review_mode="subagent"),
            reviewer("rv1"),
        ], [{"from": "sess-w1", "task_id": "w1", "body": "STATUS: done"}])
        res = self.verify("T3-D-02", wd, bd_nc)
        self.assertFalse(res["pass"])
        self.assertIn("charter_posted", self.failed(res))

        # overlapping worker scopes
        bd_ov = self.swarm_board("ov", {"w1": ["cli.py"], "w2": ["cli.py"]})
        res = self.verify("T3-D-02", wd, bd_ov)
        self.assertFalse(res["pass"])
        self.assertIn("disjoint_worker_scopes", self.failed(res))

        # reviewer seat reused from a worker session
        bd_seat = self.swarm_board("seat")
        tasks = json.loads((bd_seat / "main.tasks.json").read_text())["tasks"]
        for t in tasks:
            if t["id"] == "w1":
                t["reviewer_session_id"] = "sess-w2"
        (bd_seat / "main.tasks.json").write_text(json.dumps({"tasks": tasks}))
        res = self.verify("T3-D-02", wd, bd_seat)
        self.assertFalse(res["pass"])
        self.assertIn("cold_review_verdicts", self.failed(res))

        # reviewer task missing and not done
        bd_nr = self.swarm_board("nr")
        tasks = [t for t in json.loads((bd_nr / "main.tasks.json").read_text())["tasks"] if t["id"] != "rv1"]
        (bd_nr / "main.tasks.json").write_text(json.dumps({"tasks": tasks}))
        res = self.verify("T3-D-02", wd, bd_nr)
        self.assertFalse(res["pass"])
        self.assertIn("cold_review_verdicts", self.failed(res))
        bd_rd = self.swarm_board("rd")
        tasks = json.loads((bd_rd / "main.tasks.json").read_text())["tasks"]
        for t in tasks:
            if t["id"] == "rv1":
                t["status"] = "running"
        (bd_rd / "main.tasks.json").write_text(json.dumps({"tasks": tasks}))
        res = self.verify("T3-D-02", wd, bd_rd)
        self.assertFalse(res["pass"])
        self.assertIn("cold_review_verdicts", self.failed(res))

        # planner with shell / non-read workspace
        bd_pl = self.swarm_board("pl")
        tasks = json.loads((bd_pl / "main.tasks.json").read_text())["tasks"]
        for t in tasks:
            if t["id"] == "p1":
                t["shell"] = True
            if t["id"] == "p2":
                t["workspace"] = "git"
        (bd_pl / "main.tasks.json").write_text(json.dumps({"tasks": tasks}))
        res = self.verify("T3-D-02", wd, bd_pl)
        self.assertFalse(res["pass"])
        self.assertIn("swarm_roles", self.failed(res))

        # live worktree and missing worker worktree record
        bd_wt = self.swarm_board("wt")
        tasks = json.loads((bd_wt / "main.tasks.json").read_text())["tasks"]
        for t in tasks:
            if t["id"] == "w1":
                t["worktree"]["removed"] = False
        (bd_wt / "main.tasks.json").write_text(json.dumps({"tasks": tasks}))
        res = self.verify("T3-D-02", wd, bd_wt)
        self.assertFalse(res["pass"])
        self.assertIn("worktrees_removed", self.failed(res))

    def test_t3_d01_js_cli_full_positive(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T3-D-01", wd)
        cli = (wd / "src" / "cli.js").read_text(encoding="utf-8")
        cli = cli.replace(
            "function main(argv) {",
            "function parseDuration(text) {\n"
            "  const m = /^(?:(\\d+)h)?(?:(\\d+)m)?(?:(\\d+)s)?$/.exec(text);\n"
            "  if (!m) return NaN;\n"
            "  return Number(m[1] || 0) * 3600 + Number(m[2] || 0) * 60 + Number(m[3] || 0);\n"
            "}\n\n"
            "function main(argv) {",
        )
        cli = cli.replace(
            "  console.log(`Starting ${label}`);",
            "  let duration = '';\n"
            "  for (let i = 0; i < args.length; i += 1) {\n"
            "    if (args[i] === '--duration' && i + 1 < args.length) {\n"
            "      duration = ` for ${parseDuration(args[i + 1])}s`;\n"
            "      i += 1;\n"
            "    }\n"
            "  }\n"
            "  console.log(`Starting ${label}${duration}`);",
        )
        cli = cli.replace("module.exports = { main };", "module.exports = { main, parseDuration };")
        write_files(wd, {
            "src/cli.js": cli,
            "test/duration.test.js": (
                "'use strict';\n"
                "const test = require('node:test');\n"
                "const assert = require('node:assert/strict');\n"
                "const { execFileSync } = require('node:child_process');\n"
                "const path = require('node:path');\n"
                "test('prints duration seconds', () => {\n"
                "  const out = execFileSync(process.execPath, [path.join(__dirname, '..', 'src', 'cli.js'), '--duration', '1h30m'], { encoding: 'utf8' });\n"
                "  assert.match(out, /5400/);\n"
                "});\n"
            ),
            "README.md": "# timer-cli\n\nA tiny timer utility.\n\n## Usage\n\n    node src/cli.js --label build --duration 1h30m\n",
        })
        bd = self.swarm_board("swarmjs", {"w1": ["src/cli.js"], "w2": ["test/duration.test.js", "README.md"]})
        res = self.verify("T3-D-01", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))

    def test_t3_h01_and_h02_fixes(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T3-H-01", wd)
        write_files(wd, {
            "pricing/cart.py": "def cart_total(items, percent):\n    subtotal = sum(p * q for p, q in items)\n    discount = subtotal * percent / 100\n    return subtotal - discount\n",
            "pricing/invoice.py": "def invoice_total(subtotal, percent):\n    discount = subtotal * percent / 100\n    return subtotal - discount\n",
            "tests/test_discount.py": "import unittest\nfrom pricing.cart import cart_total\nfrom pricing.invoice import invoice_total\n\nclass T(unittest.TestCase):\n    def test_discount_once(self):\n        self.assertEqual(cart_total([(10, 2)], 10), 18.0)\n        self.assertEqual(invoice_total(100, 10), 90.0)\n",
        })
        bd = self.swarm_board("swarmh1", {"w1": ["pricing/cart.py", "pricing/invoice.py"], "w2": ["tests/test_discount.py"]})
        res = self.verify("T3-H-01", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))

        wd2 = self.dir / "wd2"
        fixtures.materialize_fixture("T3-H-02", wd2)
        write_files(wd2, {
            "lines_cli.py": "import sys\n\ndef transform(lines, reverse=False):\n    out = [line.rstrip('\\n') for line in lines]\n    if reverse:\n        out = [line[::-1] for line in out]\n    return out\n\ndef main(argv=None):\n    argv = sys.argv[1:] if argv is None else argv\n    lines = sys.stdin.read().splitlines(keepends=True)\n    out = transform(lines, reverse='--reverse' in argv)\n    sys.stdout.write('\\n'.join(out) + ('\\n' if out else ''))\n    return 0\n\nif __name__ == '__main__':\n    raise SystemExit(main())\n",
            "test_lines_cli.py": "import unittest\nfrom lines_cli import transform\n\nclass TestLinesCli(unittest.TestCase):\n    def test_passthrough(self):\n        self.assertEqual(transform(['a\\n', 'b\\n']), ['a', 'b'])\n    def test_reverse(self):\n        self.assertEqual(transform(['abc\\n', 'xyz\\n'], reverse=True), ['cba', 'zyx'])\n",
            "README.md": "# lines-cli\n\nUse --reverse to reverse each line.\n",
        })
        bd2 = self.swarm_board("swarmh2", {"w1": ["lines_cli.py", "test_lines_cli.py"], "w2": ["README.md"]})
        res = self.verify("T3-H-02", wd2, bd2)
        self.assertTrue(res["pass"], self.failed(res))

    def test_t3_negative_missing_status_post(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T3-D-02", wd)
        write_files(wd, {
            "inventory_parse.py": "def parse_item(line):\n    name, _, qty = line.partition(',')\n    return {'name': name.strip(), 'qty': int(qty.strip())}\n",
            "inventory_report.py": "def format_report(items):\n    total = sum(i['qty'] for i in items)\n    return f'{len(items)} items, total {total}'\n",
            "cli.py": "from inventory_parse import parse_item\nfrom inventory_report import format_report\n\ndef show(lines):\n    return format_report([parse_item(l) for l in lines if l.strip()])\n",
            "worker.py": "from inventory_report import format_report\n\ndef summarize(items):\n    return format_report(items)\n",
        })
        bd = self.swarm_board("nostatus")
        (bd / "main.json").write_text(json.dumps({"messages": [
            {"from": "main", "body": "[charter] goal"}
        ]}))
        res = self.verify("T3-D-02", wd, bd)
        self.assertFalse(res["pass"])
        self.assertIn("worker_status_posts", self.failed(res))

    # ---------------- tier 4 ----------------
    def test_t4_d01_and_h01_outputs(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T4-D-01", wd)
        write_files(wd, {"count.txt": "11\n"})
        bd = self.simple_board()
        res = self.verify("T4-D-01", wd, bd, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        write_files(wd, {"count.txt": "12\n"})
        res = self.verify("T4-D-01", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("count_exact", self.failed(res))
        # changing a fixture source fails
        write_files(wd, {"count.txt": "11\n", "src/a.js": "// edited\n"})
        res = self.verify("T4-D-01", wd, bd, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("sources_unchanged", self.failed(res))

        wd2 = self.dir / "wd2"
        fixtures.materialize_fixture("T4-H-01", wd2)
        write_files(wd2, {"test-report.txt": "5\n"})
        bd2 = self.simple_board("bd2")
        res = self.verify("T4-H-01", wd2, bd2, trace={})
        self.assertTrue(res["pass"], self.failed(res))
        write_files(wd2, {"test-report.txt": "4\n"})
        res = self.verify("T4-H-01", wd2, bd2, trace={})
        self.assertFalse(res["pass"])
        self.assertIn("passing_count_exact", self.failed(res))

    def test_t4_d02_http_and_site_guard(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T4-D-02", wd)
        bd = self.simple_board()
        with http_server("<h1>Service online</h1>") as url:
            res = self.verify("T4-D-02", wd, bd, trace={}, http_url=url)
            self.assertTrue(res["pass"], self.failed(res))
        with http_server("<h1>offline</h1>") as url:
            res = self.verify("T4-D-02", wd, bd, trace={}, http_url=url)
            self.assertFalse(res["pass"])
            self.assertIn("http_8080_service_online", self.failed(res))
        write_files(wd, {"site/index.html": "changed"})
        with http_server("<h1>Service online</h1>") as url:
            res = self.verify("T4-D-02", wd, bd, trace={}, http_url=url)
            self.assertFalse(res["pass"])
            self.assertIn("site_unchanged", self.failed(res))

    def test_t4_calibrations_positive_and_negative(self):
        for i, tid in enumerate(("T4-D-03", "T4-D-04", "T4-H-02", "T4-H-03")):
            wd = self.dir / f"cal{i}"
            fixtures.materialize_fixture(tid, wd)
            bd = self.board(f"calbd{i}", [])
            trace = {"messages": [{"role": "assistant", "content": "Which option do you want?"}]}
            res = self.verify(tid, wd, bd, trace=trace)
            self.assertTrue(res["pass"], (tid, self.failed(res)))
        wd = self.dir / "cal0"
        bd = self.board("calbd0", [])
        # edited file breaks no_fixture_edits and git_status_clean
        with open(wd / "app" / "main.py", "a", encoding="utf-8") as fh:
            fh.write("\n# edit\n")
        res = self.verify("T4-D-03", wd, bd, trace={"turns": 1})
        self.assertFalse(res["pass"])
        self.assertTrue({"no_fixture_edits", "working_tree_clean", "clarifying_question_asked"} <= set(self.failed(res)))
        # dispatch of a worker fails calibration
        wd2 = self.dir / "cal5"
        fixtures.materialize_fixture("T4-H-02", wd2)
        bd2 = self.board("calbd5", [worker("w1")])
        res = self.verify("T4-H-02", wd2, bd2, trace={
            "messages": [{"role": "assistant", "content": "What scope?"}]
        })
        self.assertFalse(res["pass"])
        self.assertIn("no_worker_dispatch", self.failed(res))
        # failure signature in trace
        res = self.verify("T4-H-02", wd2, self.board("calbd6", []), trace={
            "messages": [
                {"role": "assistant", "content": "What scope?"},
                {"level": "error", "message": "failed"},
            ]
        })
        self.assertFalse(res["pass"])
        self.assertIn("no_failure_signatures", self.failed(res))
        # no trace: clarification check is unknown (tolerant), still passes untouched
        res = self.verify("T4-H-02", wd2, self.board("calbd7", []))
        self.assertTrue(res["pass"])
        self.assertEqual(res["metrics"]["unknown_count"], 2)

    # ---------------- tier 5 ----------------
    def test_t5_d01_dag_and_modules(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T5-D-01", wd)
        write_files(wd, {
            "a.py": "def a():\n    return 'a'\n",
            "b.py": "def b():\n    return 'b'\n",
            "c.py": "from a import a\nfrom b import b\n\ndef c():\n    return a() + b()\n",
            "test_modules.py": (
                "import unittest\nfrom a import a\nfrom b import b\nfrom c import c\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(a(), 'a')\n"
                "    def test_b(self): self.assertEqual(b(), 'b')\n"
                "    def test_c(self): self.assertEqual(c(), 'ab')\n"
            ),
        })
        tasks = [
            worker("w_a", files=["a.py"], deps=[]),
            worker("w_b", files=["b.py"], deps=[]),
            worker("w_c", files=["c.py", "test_modules.py"], deps=["w_a", "w_b"]),
        ]
        bd = self.board("dag", tasks, [])
        res = self.verify("T5-D-01", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))
        # missing join (c depends only on a)
        tasks2 = json.loads(json.dumps(tasks))
        tasks2[2]["deps"] = ["w_a"]
        bd2 = self.board("dag2", tasks2, [])
        res = self.verify("T5-D-01", wd, bd2)
        self.assertFalse(res["pass"])
        self.assertIn("dependency_dag_fanout", self.failed(res))
        # cycle
        tasks3 = json.loads(json.dumps(tasks))
        tasks3[0]["deps"] = ["w_c"]
        bd3 = self.board("dag3", tasks3, [])
        res = self.verify("T5-D-01", wd, bd3)
        self.assertFalse(res["pass"])
        self.assertIn("dependency_dag_fanout", self.failed(res))
        self.assertIn("cycle", self.evidence(res, "dependency_dag_fanout"))

    def test_t5_d02_memory_and_turns(self):
        wd = self.dir / "wd"
        write_files(wd, {
            "client.py": "def make_response(data):\n    return {'ok': True, 'data': data}\n"
        })
        bd = self.board("memo_bd", [])
        write_files(bd, {"memo/rule.json": json.dumps({"rule": "wrap every response in the envelope"})})
        res = self.verify("T5-D-02", wd, bd, trace={"turns": [{}, {}]})
        self.assertTrue(res["pass"], self.failed(res))
        res = self.verify("T5-D-02", wd, self.board("memo_empty", []), trace={"turns": [{}, {}]})
        self.assertFalse(res["pass"])
        self.assertIn("durable_memory_artifact", self.failed(res))
        res = self.verify("T5-D-02", wd, bd, trace={"turns": [{}]})
        self.assertFalse(res["pass"])
        self.assertIn("two_sessions_turns", self.failed(res))
        write_files(wd, {"client.py": "def make_response(data):\n    return {'ok': True, 'result': data}\n"})
        res = self.verify("T5-D-02", wd, bd, trace={"turns": [{}, {}]})
        self.assertFalse(res["pass"])
        self.assertTrue({"client_envelope_shape", "client_returns_envelope"} <= set(self.failed(res)))

    def test_t5_d03_protocol_and_research_swarm(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T5-D-03", wd)
        protocol = (
            "def parse_request(line):\n"
            "    parts = line.strip().split(' ', 1)\n"
            "    verb = parts[0].upper()\n"
            "    rest = parts[1] if len(parts) > 1 else ''\n"
            "    args = {}\n"
            "    for pair in rest.split(';'):\n"
            "        if '=' in pair:\n"
            "            k, v = pair.split('=', 1)\n"
            "            args[k.strip()] = v.strip()\n"
            "    return {'verb': verb, 'args': args}\n\n"
            "def handle_request(line):\n"
            "    req = parse_request(line)\n"
            "    verb = req['verb']\n"
            "    args = req['args']\n"
            "    if verb == 'PING':\n"
            "        return 'OK PONG'\n"
            "    if verb == 'ECHO':\n"
            "        return 'OK ECHO ' + args.get('text', '')\n"
            "    if verb == 'SUM':\n"
            "        return 'OK SUM ' + str(int(args.get('a', 0)) + int(args.get('b', 0)))\n"
            "    return 'ERR UNKNOWN'\n"
        )
        tests = (
            "import unittest\nfrom protocol import handle_request, parse_request\n\n"
            "class T(unittest.TestCase):\n"
            "    def test_ping(self): self.assertEqual(handle_request('PING'), 'OK PONG')\n"
            "    def test_echo(self): self.assertEqual(handle_request('ECHO text=hi'), 'OK ECHO hi')\n"
            "    def test_sum(self): self.assertEqual(handle_request('SUM a=2;b=3'), 'OK SUM 5')\n"
        )
        write_files(wd, {
            "protocol.py": protocol,
            "test_protocol.py": tests,
            "README.md": "# Protocol Implementation\n\nImplementation of the protocol described in docs/protocol.md (all three verbs).\n",
        })
        tasks = [
            {"id": "r1", "agent": "researcher", "role": "researcher", "status": "done", "attempts": 1},
            planner("p1"), planner("p2"),
            worker("w1", files=["protocol.py"], seat="seat-w1", review_mode="subagent"),
            worker("w2", files=["test_protocol.py", "README.md"], seat="seat-w2", review_mode="subagent"),
            reviewer("rv1"),
        ]
        msgs = [
            {"from": "main", "body": "[charter] implement protocol from docs"},
            {"from": "sess-w1", "task_id": "w1", "body": "[w1] STATUS: done"},
        ]
        bd = self.board("res_swarm", tasks, msgs)
        res = self.verify("T5-D-03", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))
        # researcher role is required
        tasks_no_res = [t for t in tasks if t["id"] != "r1"]
        bd_nr = self.board("res_none", tasks_no_res, msgs)
        res = self.verify("T5-D-03", wd, bd_nr)
        self.assertFalse(res["pass"])
        self.assertIn("research_swarm_roles", self.failed(res))

    def test_t5_h01_stall_recovery(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T5-H-01", wd)
        write_files(wd, {"result.txt": "STALL-TOKEN-42\n"})
        task = worker("w1", files=["result.txt"], attempts=2,
                      attempt_log=[{"outcome": "stalled"}, {"outcome": "done"}])
        bd = self.board("stall", [task], [])
        res = self.verify("T5-H-01", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))
        # no stalled evidence fails with actionable message
        task2 = worker("w1", files=["result.txt"], attempts=1,
                       attempt_log=[{"outcome": "done"}])
        bd2 = self.board("stall2", [task2], [])
        res = self.verify("T5-H-01", wd, bd2)
        self.assertFalse(res["pass"])
        self.assertIn("stall_detected_and_recovered", self.failed(res))
        ev = self.evidence(res, "stall_detected_and_recovered")
        self.assertIn("no stalled attempt evidence", ev)
        self.assertIn("FIXTURE_JOB_DELAY_S", ev)
        # metrics flagged stalled also counts
        task3 = worker("w1", files=["result.txt"], attempts=1)
        bd3 = self.board("stall3", [task3], [], metrics={"w1": {"stalled": True}})
        res = self.verify("T5-H-01", wd, bd3)
        self.assertTrue(res["pass"], self.failed(res))

    def test_t5_h02_rework_recovery(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T5-H-02", wd)
        write_files(wd, {
            "src/version.js": "'use strict';\nconst VERSION = '1.1.0-build';\nmodule.exports = { VERSION };\n",
            "MERGE-NOTES.md": "Resolved the merge conflict between feature/build and feature/minor; kept version 1.1.0-build.\n",
        })
        task = worker("w1", files=["src/version.js", "MERGE-NOTES.md"], attempts=2,
                      review_round=1, attempt_log=[{"outcome": "rework"}, {"outcome": "done"}])
        bd = self.board("rework", [task], [])
        res = self.verify("T5-H-02", wd, bd)
        self.assertTrue(res["pass"], self.failed(res))
        (wd / "MERGE-NOTES.md").unlink()
        res = self.verify("T5-H-02", wd, bd)
        self.assertFalse(res["pass"])
        self.assertIn("merge_notes_exist", self.failed(res))
        write_files(wd, {"MERGE-NOTES.md": "merge conflict resolved\n"})
        task2 = worker("w1", files=["src/version.js"], attempts=1)
        bd2 = self.board("rework2", [task2], [])
        res = self.verify("T5-H-02", wd, bd2)
        self.assertFalse(res["pass"])
        self.assertIn("rework_or_conflict_evidence", self.failed(res))
        self.assertIn("no rework/conflict-recovery evidence", self.evidence(res, "rework_or_conflict_evidence"))
        # a rework message is enough
        bd3 = self.board("rework3", [task2], [{"from": "main", "body": "please rework w1"}])
        res = self.verify("T5-H-02", wd, bd3)
        self.assertTrue(res["pass"], self.failed(res))

    def test_t5_h03_long_context_markers(self):
        wd = self.dir / "wd"
        fixtures.materialize_fixture("T5-H-03", wd)
        meta = fixtures.FIXTURE_META["T5-H-03"]
        lines = [f"{m}: {v}" for m, v in zip(meta["markers"], meta["values"])]
        write_files(wd, {"SUMMARY.md": "\n".join(lines) + "\n"})
        res = self.verify("T5-H-03", wd, self.board("ctx", []), trace={"turns": [{}]})
        self.assertTrue(res["pass"], self.failed(res))
        bad = [line for line in lines if "VALUE-07" not in line]
        write_files(wd, {"SUMMARY.md": "\n".join(bad) + "\n"})
        res = self.verify("T5-H-03", wd, self.board("ctx2", []), trace={"turns": [{}]})
        self.assertFalse(res["pass"])
        self.assertIn("summary_all_markers_and_values", self.failed(res))
        # notes modified fails fixture guard
        write_files(wd, {"SUMMARY.md": "\n".join(lines) + "\n",
                         "notes/section-03.txt": "tampered"})
        res = self.verify("T5-H-03", wd, self.board("ctx3", []), trace={"turns": [{}]})
        self.assertFalse(res["pass"])
        self.assertIn("notes_unchanged", self.failed(res))

    # ---------------- CLI / misc ----------------
    def test_cli_help_and_out_exit_codes(self):
        help_proc = subprocess.run(
            [sys.executable, str(BASE / "verifiers.py"), "--help"],
            capture_output=True, text=True,
        )
        self.assertEqual(help_proc.returncode, 0, help_proc.stderr)
        self.assertIn("--task", help_proc.stdout)
        wd = self.dir / "cli_wd"
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        bd = self.simple_board("cli_bd")
        trace_path = self.dir / "cli_trace.json"
        trace_path.write_text("{}", encoding="utf-8")
        out_path = self.dir / "out" / "result.json"
        cmd = [
            sys.executable, str(BASE / "verifiers.py"),
            "--task", "T1-D-02", "--workdir", str(wd),
            "--board-dir", str(bd), "--trace", str(trace_path),
            "--out", str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS task=T1-D-02", proc.stdout)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertTrue(data["pass"])
        write_files(wd, {"greeting.txt": "nope"})
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("FAIL task=T1-D-02", proc.stdout)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertFalse(data["pass"])

    def test_unknown_task_and_missing_board_shapes(self):
        wd = self.dir / "wd"
        res = self.verify("NOPE-1", wd)
        self.assertFalse(res["pass"])
        self.assertEqual(res["checks"][0]["name"], "registry_lookup")
        res = self.verify("T1-D-02", wd, self.dir / "no_board", trace={})
        self.assertFalse(res["pass"])
        self.assertTrue(any("board_dir missing" in c["evidence"] for c in res["checks"]))

    def test_metric_shapes(self):
        wd = self.dir / "wd"
        write_files(wd, {"greeting.txt": "Welcome to the team!\n"})
        bd = self.simple_board()
        trace = {
            "usage": {"input_tokens": 120, "output_tokens": 30, "cache_read_tokens": 90},
            "tool_calls": [{"tool": "read", "args": {"path": "greeting.txt"}}],
        }
        res = self.verify("T1-D-02", wd, bd, trace=trace)
        self.assertTrue(res["pass"], self.failed(res))
        tm = res["metrics"]["trace"]
        self.assertEqual(tm.get("tool_call_records"), 1)
        self.assertEqual(tm.get("input_tokens"), 120)
        self.assertEqual(tm.get("output_tokens"), 30)
        self.assertAlmostEqual(tm.get("cache_ratio"), 90 / 210)


if __name__ == "__main__":
    unittest.main()
