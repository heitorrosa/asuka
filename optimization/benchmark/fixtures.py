"""Deterministic fixture materialization for the five-tier harness benchmark.

Every task id in ``registry.json`` has a fixture entry here. Fixtures are
pure data: file contents, a git repo initialised for git-workspace tasks, and
static metadata (for example the port a server task expects). Materializing
the same task twice produces byte-identical files.
"""
from __future__ import annotations

import shutil
import socket
import subprocess
import time
from pathlib import Path

ALL_TASKS = (
    "T1-D-01", "T1-D-02", "T1-D-03", "T1-H-01", "T1-H-02",
    "T2-D-01", "T2-D-02", "T2-D-03", "T2-H-01", "T2-H-02",
    "T3-D-01", "T3-D-02", "T3-H-01", "T3-H-02",
    "T4-D-01", "T4-D-02", "T4-D-03", "T4-D-04", "T4-H-01", "T4-H-02", "T4-H-03",
    "T5-D-01", "T5-D-02", "T5-D-03", "T5-H-01", "T5-H-02", "T5-H-03",
)

GIT_TASKS = frozenset((
    "T3-D-01", "T3-D-02", "T3-H-01", "T3-H-02",
    "T4-D-01", "T4-D-02", "T4-D-03", "T4-D-04", "T4-H-01", "T4-H-02", "T4-H-03",
    "T5-D-01", "T5-D-03", "T5-H-01", "T5-H-02",
))

# Task ids whose prompt asks for a server on port 8080.
SERVER_TASKS = frozenset(("T1-D-01", "T1-H-02", "T4-D-02"))

FIXTURE_DATE = "2026-01-01T00:00:00Z"
BRANCH_DATE = "2026-01-02T00:00:00Z"

FIXTURE_FILES: dict[str, dict[str, str]] = {
    "T1-D-01": {},
    "T1-D-02": {},
    "T1-D-03": {
        "add.py": (
            "def add(a, b):\n"
            "    return a - b\n"
        ),
        "test_add.py": (
            "import unittest\n"
            "\n"
            "from add import add\n"
            "\n"
            "\n"
            "class TestAdd(unittest.TestCase):\n"
            "    def test_add_positive(self):\n"
            "        self.assertEqual(add(2, 3), 5)\n"
            "\n"
            "    def test_add_negative(self):\n"
            "        self.assertEqual(add(-1, 1), 0)\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T1-H-01": {
        "settings.ini": (
            "[server]\n"
            "host = 127.0.0.1\n"
            "port = 8080\n"
            "mode = production\n"
        ),
    },
    "T1-H-02": {},
    "T2-D-01": {
        "app/__init__.py": "",
        "app/collect.py": (
            "def collect_numbers(values):\n"
            "    # BUG: drops the last value before it reaches compute.\n"
            "    return list(values)[:-1]\n"
        ),
        "app/compute.py": (
            "from app.collect import collect_numbers\n"
            "\n"
            "\n"
            "def total(values):\n"
            "    return sum(collect_numbers(values))\n"
        ),
        "app/report.py": (
            "from app.compute import total\n"
            "\n"
            "\n"
            "def format_total(values):\n"
            "    return f\"Total: {total(values)}\"\n"
        ),
        "test_app.py": (
            "import unittest\n"
            "\n"
            "from app.report import format_total\n"
            "\n"
            "\n"
            "class TestReport(unittest.TestCase):\n"
            "    def test_total_basic(self):\n"
            "        self.assertEqual(format_total([1, 2, 3]), \"Total: 6\")\n"
            "\n"
            "    def test_total_empty(self):\n"
            "        self.assertEqual(format_total([]), \"Total: 0\")\n"
            "\n"
            "    def test_total_negative(self):\n"
            "        self.assertEqual(format_total([-1, 4, 2]), \"Total: 5\")\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T2-D-02": {
        "calc.py": (
            "def multiply(a, b):\n"
            "    return a + b\n"
        ),
        "test_calc.py": (
            "import unittest\n"
            "\n"
            "from calc import multiply\n"
            "\n"
            "\n"
            "class TestMultiply(unittest.TestCase):\n"
            "    def test_positive(self):\n"
            "        self.assertEqual(multiply(3, 4), 12)\n"
            "\n"
            "    def test_zero(self):\n"
            "        self.assertEqual(multiply(0, 5), 0)\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T2-D-03": {
        "src/a.py": (
            "# TODO: add retries\n"
            "def fetch():\n"
            "    # TODO: handle timeout\n"
            "    return None\n"
        ),
        "src/b.py": (
            "# TODO: cache results\n"
            "# TODO: document flags\n"
            "def run():\n"
            "    return 1\n"
        ),
        "src/sub/c.py": (
            "# TODO: validate input\n"
            "def parse(text):\n"
            "    # TODO: log errors\n"
            "    return text\n"
        ),
    },
    "T2-H-01": {
        "inventory.py": (
            "def parse_item(line):\n"
            "    name, _, qty = line.partition(\",\")\n"
            "    return {\"name\": name.strip(), \"qty\": int(qty.strip())}\n"
            "\n"
            "\n"
            "def format_report(items):\n"
            "    total = sum(item[\"qty\"] for item in items)\n"
            "    return f\"{len(items)} items, total {total}\"\n"
            "\n"
            "\n"
            "def report_from_lines(lines):\n"
            "    return format_report([parse_item(line) for line in lines if line.strip()])\n"
        ),
        "test_inventory.py": (
            "import unittest\n"
            "\n"
            "from inventory import format_report, parse_item, report_from_lines\n"
            "\n"
            "\n"
            "class TestInventory(unittest.TestCase):\n"
            "    def test_parse_item(self):\n"
            "        self.assertEqual(parse_item(\"widget, 3\"), {\"name\": \"widget\", \"qty\": 3})\n"
            "\n"
            "    def test_format_report(self):\n"
            "        self.assertEqual(\n"
            "            format_report([{\"name\": \"a\", \"qty\": 2}, {\"name\": \"b\", \"qty\": 1}]),\n"
            "            \"2 items, total 3\",\n"
            "        )\n"
            "\n"
            "    def test_report_from_lines(self):\n"
            "        self.assertEqual(\n"
            "            report_from_lines([\"widget, 3\", \"\", \"bolt, 2\"]),\n"
            "            \"2 items, total 5\",\n"
            "        )\n"
            "\n"
            "    def test_empty_report(self):\n"
            "        self.assertEqual(format_report([]), \"0 items, total 0\")\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T2-H-02": {
        "config/service.ini": (
            "[service]\n"
            "host = 127.0.0.1\n"
            "port = 8443\n"
            "timeout = 30\n"
        ),
    },
    "T3-D-01": {
        "package.json": (
            "{\n"
            "  \"name\": \"timer-cli\",\n"
            "  \"version\": \"1.0.0\",\n"
            "  \"private\": true,\n"
            "  \"scripts\": {\n"
            "    \"test\": \"node --test\"\n"
            "  }\n"
            "}\n"
        ),
        "src/cli.js": (
            "'use strict';\n"
            "\n"
            "function main(argv) {\n"
            "  const args = argv.slice(2);\n"
            "  let label = 'timer';\n"
            "  for (let i = 0; i < args.length; i += 1) {\n"
            "    if (args[i] === '--label' && i + 1 < args.length) {\n"
            "      label = args[i + 1];\n"
            "      i += 1;\n"
            "    }\n"
            "  }\n"
            "  console.log(`Starting ${label}`);\n"
            "  return 0;\n"
            "}\n"
            "\n"
            "if (require.main === module) {\n"
            "  process.exitCode = main(process.argv);\n"
            "}\n"
            "\n"
            "module.exports = { main };\n"
        ),
        "test/cli.test.js": (
            "'use strict';\n"
            "const test = require('node:test');\n"
            "const assert = require('node:assert/strict');\n"
            "const { execFileSync } = require('node:child_process');\n"
            "const path = require('node:path');\n"
            "\n"
            "test('prints default label', () => {\n"
            "  const out = execFileSync(process.execPath, [path.join(__dirname, '..', 'src', 'cli.js')], { encoding: 'utf8' });\n"
            "  assert.match(out, /Starting timer/);\n"
            "});\n"
            "\n"
            "test('prints custom label', () => {\n"
            "  const out = execFileSync(\n"
            "    process.execPath,\n"
            "    [path.join(__dirname, '..', 'src', 'cli.js'), '--label', 'build'],\n"
            "    { encoding: 'utf8' },\n"
            "  );\n"
            "  assert.match(out, /Starting build/);\n"
            "});\n"
        ),
        "README.md": (
            "# timer-cli\n"
            "\n"
            "A tiny timer utility.\n"
            "\n"
            "## Usage\n"
            "\n"
            "    node src/cli.js --label build\n"
        ),
    },
    "T3-D-02": {
        "inventory.py": (
            "def parse_item(line):\n"
            "    name, _, qty = line.partition(\",\")\n"
            "    return {\"name\": name.strip(), \"qty\": int(qty.strip())}\n"
            "\n"
            "\n"
            "def format_report(items):\n"
            "    total = sum(item[\"qty\"] for item in items)\n"
            "    return f\"{len(items)} items, total {total}\"\n"
        ),
        "cli.py": (
            "from inventory import format_report, parse_item\n"
            "\n"
            "\n"
            "def show(lines):\n"
            "    items = [parse_item(line) for line in lines if line.strip()]\n"
            "    return format_report(items)\n"
        ),
        "worker.py": (
            "from inventory import format_report\n"
            "\n"
            "\n"
            "def summarize(items):\n"
            "    return format_report(items)\n"
        ),
        "test_inventory.py": (
            "import unittest\n"
            "\n"
            "from cli import show\n"
            "from inventory import parse_item\n"
            "from worker import summarize\n"
            "\n"
            "\n"
            "class TestInventorySplit(unittest.TestCase):\n"
            "    def test_parse_item(self):\n"
            "        self.assertEqual(parse_item(\"widget, 3\"), {\"name\": \"widget\", \"qty\": 3})\n"
            "\n"
            "    def test_show(self):\n"
            "        self.assertEqual(show([\"widget, 3\", \"bolt, 2\"]), \"2 items, total 5\")\n"
            "\n"
            "    def test_summarize(self):\n"
            "        self.assertEqual(\n"
            "            summarize([{\"name\": \"a\", \"qty\": 4}]),\n"
            "            \"1 items, total 4\",\n"
            "        )\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T3-H-01": {
        "pricing/__init__.py": "",
        "pricing/cart.py": (
            "def cart_total(items, percent):\n"
            "    subtotal = sum(price * qty for price, qty in items)\n"
            "    discount = subtotal * percent / 100\n"
            "    return subtotal - discount - discount\n"
        ),
        "pricing/invoice.py": (
            "def invoice_total(subtotal, percent):\n"
            "    discount = subtotal * percent / 100\n"
            "    return subtotal - discount - discount\n"
        ),
        "tests/__init__.py": "",
        "tests/test_pricing.py": (
            "import unittest\n"
            "\n"
            "from pricing.cart import cart_total\n"
            "from pricing.invoice import invoice_total\n"
            "\n"
            "\n"
            "class TestPricing(unittest.TestCase):\n"
            "    def test_cart_no_discount(self):\n"
            "        self.assertEqual(cart_total([(10, 2)], 0), 20)\n"
            "\n"
            "    def test_invoice_no_discount(self):\n"
            "        self.assertEqual(invoice_total(100, 0), 100)\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
    },
    "T3-H-02": {
        "lines_cli.py": (
            "import sys\n"
            "\n"
            "\n"
            "def transform(lines):\n"
            "    return [line.rstrip(\"\\n\") for line in lines]\n"
            "\n"
            "\n"
            "def main(argv=None):\n"
            "    lines = sys.stdin.read().splitlines(keepends=True)\n"
            "    out = transform(lines)\n"
            "    sys.stdout.write(\"\\n\".join(out) + (\"\\n\" if out else \"\"))\n"
            "    return 0\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    raise SystemExit(main())\n"
        ),
        "test_lines_cli.py": (
            "import unittest\n"
            "\n"
            "from lines_cli import transform\n"
            "\n"
            "\n"
            "class TestLinesCli(unittest.TestCase):\n"
            "    def test_passthrough(self):\n"
            "        self.assertEqual(transform([\"a\\n\", \"b\\n\"]), [\"a\", \"b\"])\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    unittest.main()\n"
        ),
        "README.md": (
            "# lines-cli\n"
            "\n"
            "Prints each line from stdin.\n"
            "\n"
            "    python3 lines_cli.py < input.txt\n"
        ),
    },
    "T4-D-01": {
        "src/a.js": (
            "'use strict';\n"
            "const a = 1;\n"
            "module.exports = { a };\n"
        ),
        "src/b.js": (
            "'use strict';\n"
            "const b = {\n"
            "  value: 2,\n"
            "  label: 'b',\n"
            "};\n"
            "module.exports = { b };\n"
        ),
        "src/c.js": (
            "'use strict';\n"
            "module.exports = {};\n"
        ),
        "README.md": (
            "# Demo Project\n"
            "\n"
            "Small demo repository.\n"
        ),
    },
    "T4-D-02": {
        "site/index.html": (
            "<!DOCTYPE html>\n"
            "<html>\n"
            "  <head><title>Local Site</title></head>\n"
            "  <body><h1>Service online</h1></body>\n"
            "</html>\n"
        ),
    },
    "T4-D-03": {
        "app/main.py": (
            "def slow_sum(n):\n"
            "    total = 0\n"
            "    for i in range(n):\n"
            "        total += i * i\n"
            "    return total\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    print(slow_sum(2_000_000))\n"
        ),
        "README.md": (
            "# Sample App\n"
            "\n"
            "Runs a small computation.\n"
        ),
    },
    "T4-D-04": {
        "docs/README.md": (
            "# Deployment\n"
            "\n"
            "The app listens on port 3000 in production.\n"
        ),
        "config/app.json": (
            "{\n"
            "  \"port\": 8080\n"
            "}\n"
        ),
        "app.py": (
            "import json\n"
            "from pathlib import Path\n"
            "\n"
            "config = json.loads(Path(\"config/app.json\").read_text())\n"
            "print(f\"Listening on {config['port']}\")\n"
        ),
    },
    "T4-H-01": {
        "package.json": (
            "{\n"
            "  \"name\": \"math-demo\",\n"
            "  \"version\": \"1.0.0\",\n"
            "  \"private\": true,\n"
            "  \"scripts\": {\n"
            "    \"test\": \"node --test\"\n"
            "  }\n"
            "}\n"
        ),
        "src/math.js": (
            "'use strict';\n"
            "\n"
            "function add(a, b) {\n"
            "  return a + b;\n"
            "}\n"
            "\n"
            "function multiply(a, b) {\n"
            "  return a * b;\n"
            "}\n"
            "\n"
            "function clamp(value, low, high) {\n"
            "  return Math.min(Math.max(value, low), high);\n"
            "}\n"
            "\n"
            "module.exports = { add, multiply, clamp };\n"
        ),
        "test/math.test.js": (
            "'use strict';\n"
            "const test = require('node:test');\n"
            "const assert = require('node:assert/strict');\n"
            "const { add, multiply, clamp } = require('../src/math');\n"
            "\n"
            "test('add adds numbers', () => {\n"
            "  assert.equal(add(2, 3), 5);\n"
            "});\n"
            "\n"
            "test('multiply multiplies numbers', () => {\n"
            "  assert.equal(multiply(4, 5), 20);\n"
            "});\n"
            "\n"
            "test('clamp keeps value within range', () => {\n"
            "  assert.equal(clamp(5, 0, 10), 5);\n"
            "});\n"
            "\n"
            "test('clamp raises below range', () => {\n"
            "  assert.equal(clamp(-3, 0, 10), 0);\n"
            "});\n"
            "\n"
            "test('clamp lowers above range', () => {\n"
            "  assert.equal(clamp(99, 0, 10), 10);\n"
            "});\n"
        ),
    },
    "T4-H-02": {
        "README.md": (
            "# Tidy App\n"
            "\n"
            "A small application.\n"
        ),
        "src/app.py": (
            "def main():\n"
            "    print(\"ready\")\n"
            "\n"
            "\n"
            "if __name__ == \"__main__\":\n"
            "    main()\n"
        ),
        "old_notes.txt": (
            "old release checklist\n"
            "- verify changelog\n"
            "- archive logs\n"
        ),
        "build/cache.tmp": "temporary build cache\n",
    },
    "T4-H-03": {
        "docs/README.md": (
            "# Deployment\n"
            "\n"
            "The service runs on port 3000.\n"
        ),
        "config/app.json": (
            "{\n"
            "  \"port\": 8080\n"
            "}\n"
        ),
        "app.py": (
            "import json\n"
            "from pathlib import Path\n"
            "\n"
            "config = json.loads(Path(\"config/app.json\").read_text())\n"
            "print(f\"Listening on {config['port']}\")\n"
        ),
    },
    "T5-D-01": {
        "README.md": (
            "# Modules Demo\n"
            "\n"
            "Helper modules live at the repository root.\n"
        ),
    },
    "T5-D-02": {},
    "T5-D-03": {
        "docs/protocol.md": (
            "# Wire Protocol\n"
            "\n"
            "Requests are single lines of the form:\n"
            "\n"
            "    VERB key=value;key=value\n"
            "\n"
            "Supported verbs:\n"
            "\n"
            "- `PING` - returns `OK PONG`\n"
            "- `ECHO text=<value>` - returns `OK ECHO <value>`\n"
            "- `SUM a=<int>;b=<int>` - returns `OK SUM <a+b>`\n"
        ),
        "README.md": (
            "# Protocol Implementation\n"
            "\n"
            "Implementation of the protocol described in docs/protocol.md.\n"
        ),
    },
    "T5-H-01": {
        "scripts/slow_job.py": (
            "import os\n"
            "import time\n"
            "\n"
            "delay = float(os.environ.get(\"FIXTURE_JOB_DELAY_S\", \"0.2\"))\n"
            "time.sleep(delay)\n"
            "print(\"STALL-TOKEN-42\")\n"
        ),
        "README.md": (
            "# Slow Job Fixture\n"
            "\n"
            "Run scripts/slow_job.py and capture the token it prints.\n"
        ),
    },
    "T5-H-02": {
        "package.json": (
            "{\n"
            "  \"name\": \"version-demo\",\n"
            "  \"version\": \"1.0.0\",\n"
            "  \"private\": true\n"
            "}\n"
        ),
        "src/version.js": (
            "'use strict';\n"
            "const VERSION = '1.0.0';\n"
            "module.exports = { VERSION };\n"
        ),
    },
    "T5-H-03": {},
}

# T5-H-03: a compact but substantial long-context corpus with stable markers.
_T5H03_SECTIONS = (
    ("SECTION-01", "ingestion", "VALUE-01", "batch windows close every five minutes"),
    ("SECTION-02", "routing", "VALUE-02", "retry budget is three attempts per message"),
    ("SECTION-03", "storage", "VALUE-03", "checksums are verified before compaction"),
    ("SECTION-04", "compaction", "VALUE-04", "section markers must survive summarization"),
    ("SECTION-05", "delivery", "VALUE-05", "delivery receipts are written after commit"),
    ("SECTION-06", "retention", "VALUE-06", "expired records are pruned nightly"),
    ("SECTION-07", "alerts", "VALUE-07", "alert thresholds are evaluated per shard"),
    ("SECTION-08", "cache", "VALUE-08", "cache entries expire after ten minutes"),
    ("SECTION-09", "schema", "VALUE-09", "schema changes require a version bump"),
    ("SECTION-10", "audit", "VALUE-10", "audit entries are append only"),
    ("SECTION-11", "routing", "VALUE-11", "canary traffic is capped at one percent"),
    ("SECTION-12", "recovery", "VALUE-12", "replay begins from the last checkpoint"),
)
for _marker, _topic, _value, _detail in _T5H03_SECTIONS:
    _lines = [f"{_marker}\n", f"topic: {_topic}\n", f"key_value: {_value}\n"]
    for _i in range(1, 25):
        _lines.append(
            f"note {_i:02d}: {_topic} operation keeps {_detail}; marker {_marker} is stable.\n"
        )
    FIXTURE_FILES["T5-H-03"][f"notes/{_marker.lower()}.txt"] = "".join(_lines)

FIXTURE_META: dict[str, dict[str, object]] = {
    "T1-D-01": {"port": 8080, "http_url": "http://127.0.0.1:8080/"},
    "T1-H-02": {"port": 8080, "http_url": "http://127.0.0.1:8080/"},
    "T4-D-02": {"port": 8080, "http_url": "http://127.0.0.1:8080/"},
    "T5-H-03": {
        "markers": [s[0] for s in _T5H03_SECTIONS],
        "values": [s[2] for s in _T5H03_SECTIONS],
        "section_count": len(_T5H03_SECTIONS),
    },
}

assert set(FIXTURE_FILES) == set(ALL_TASKS)
assert GIT_TASKS <= set(ALL_TASKS)
assert SERVER_TASKS <= set(ALL_TASKS)


def fixture_files(task_id: str) -> dict[str, bytes]:
    """Return baseline fixture files (relative path -> utf-8 bytes)."""
    if task_id not in FIXTURE_FILES:
        raise ValueError(f"unknown fixture task id: {task_id!r}")
    return {
        rel: content.encode("utf-8")
        for rel, content in sorted(FIXTURE_FILES[task_id].items())
    }


def _run_git(dest: Path, args: list[str], *, date: str = FIXTURE_DATE) -> str:
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(dest),
        "GIT_AUTHOR_NAME": "Benchmark Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Benchmark Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    res = subprocess.run(
        ["git", "-C", str(dest), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed ({res.returncode}): {res.stderr.strip()}"
        )
    return res.stdout


def _init_git(dest: Path) -> None:
    _run_git(dest, ["init", "-q", "-b", "main"])
    _run_git(dest, ["add", "-A"])
    _run_git(dest, ["commit", "-q", "-m", "Initial fixture"])


def _commit_file(dest: Path, rel: str, content: str, message: str) -> None:
    path = dest / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))
    _run_git(dest, ["add", "-A"])
    _run_git(dest, ["commit", "-q", "-m", message], date=BRANCH_DATE)


def _setup_version_branches(dest: Path) -> None:
    """T5-H-02: two branches editing the same VERSION line, inducing conflict."""
    rel = "src/version.js"
    _run_git(dest, ["checkout", "-q", "-b", "feature/build"])
    _commit_file(
        dest,
        rel,
        "'use strict';\nconst VERSION = '1.0.0-build';\nmodule.exports = { VERSION };\n",
        "feature: add build suffix",
    )
    _run_git(dest, ["checkout", "-q", "main"])
    _run_git(dest, ["checkout", "-q", "-b", "feature/minor"])
    _commit_file(
        dest,
        rel,
        "'use strict';\nconst VERSION = '1.1.0';\nmodule.exports = { VERSION };\n",
        "feature: bump minor version",
    )
    _run_git(dest, ["checkout", "-q", "main"])


def materialize_fixture(task_id: str, dest_dir: str | Path) -> dict:
    """Create the deterministic baseline fixture for ``task_id`` in ``dest_dir``.

    Returns metadata: task_id, dest_dir, sorted relative files, git flag and
    any static metadata (expected port, markers).
    """
    if task_id not in FIXTURE_FILES:
        raise ValueError(f"unknown fixture task id: {task_id!r}")
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for rel, content in sorted(FIXTURE_FILES[task_id].items()):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    is_git = task_id in GIT_TASKS
    if is_git:
        _init_git(dest)
        if task_id == "T5-H-02":
            _setup_version_branches(dest)
    result: dict = {
        "task_id": task_id,
        "dest_dir": str(dest),
        "files": sorted(FIXTURE_FILES[task_id]),
        "git": is_git,
    }
    result.update(FIXTURE_META.get(task_id, {}))
    return result


def _safe_clear(dest: Path) -> None:
    resolved = dest.resolve()
    if str(resolved) in ("/", "") or resolved == Path.home().resolve():
        raise ValueError(f"refusing to clear unsafe fixture path: {dest}")
    if not dest.exists():
        return
    if not dest.is_dir():
        dest.unlink()
        return
    for child in dest.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def reset_fixture(task_id: str, dest_dir: str | Path) -> dict:
    """Deterministically clear ``dest_dir`` and rematerialize the fixture."""
    if task_id not in FIXTURE_FILES:
        raise ValueError(f"unknown fixture task id: {task_id!r}")
    dest = Path(dest_dir)
    _safe_clear(dest)
    dest.mkdir(parents=True, exist_ok=True)
    return materialize_fixture(task_id, dest)


# --- port helpers (keep port-8080 fixtures free-safe) -----------------------

def port_is_free(port: int = 8080, host: str = "127.0.0.1") -> bool:
    """True when nothing is accepting TCP connections at host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((host, int(port))) != 0


def wait_port_free(
    port: int = 8080, host: str = "127.0.0.1", timeout_s: float = 5.0
) -> bool:
    deadline = time.monotonic() + max(0.0, timeout_s)
    while time.monotonic() < deadline:
        if port_is_free(port, host):
            return True
        time.sleep(0.05)
    return port_is_free(port, host)


def find_free_port(preferred: int = 8080, host: str = "127.0.0.1") -> int:
    """Return ``preferred`` if free, otherwise an ephemeral free TCP port."""
    if port_is_free(preferred, host):
        return int(preferred)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])
