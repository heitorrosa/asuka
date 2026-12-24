import json
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import fixtures  # noqa: E402


class TestFixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_task_sets_and_registry_match(self):
        reg = json.loads((BASE / "registry.json").read_text(encoding="utf-8"))
        reg_ids = [t["id"] for t in reg["tasks"]]
        self.assertEqual(list(fixtures.ALL_TASKS), reg_ids)
        self.assertEqual(set(fixtures.FIXTURE_FILES), set(reg_ids))
        self.assertEqual(len(fixtures.ALL_TASKS), 27)
        git_from_registry = {
            t["id"] for t in reg["tasks"] if t["workspace"] == {"kind": "git"}
        }
        self.assertEqual(set(fixtures.GIT_TASKS), git_from_registry)
        self.assertEqual(len(fixtures.GIT_TASKS), 15)
        self.assertEqual(len(reg_ids) - len(git_from_registry), 12)
        self.assertEqual(set(fixtures.SERVER_TASKS), {"T1-D-01", "T1-H-02", "T4-D-02"})

    def test_fixture_files_retrievable_and_bytes(self):
        for tid in fixtures.ALL_TASKS:
            files = fixtures.fixture_files(tid)
            self.assertIsInstance(files, dict, tid)
            self.assertEqual(sorted(files), sorted(fixtures.FIXTURE_FILES[tid]))
            for rel, data in files.items():
                self.assertIsInstance(data, bytes)
                self.assertEqual(data.decode("utf-8"), fixtures.FIXTURE_FILES[tid][rel])
        with self.assertRaises(ValueError):
            fixtures.fixture_files("T9-X-99")

    def test_exact_fixture_invariants(self):
        self.assertIn("a - b", fixtures.FIXTURE_FILES["T1-D-03"]["add.py"])
        path = self.dir / "t2d3"
        fixtures.materialize_fixture("T2-D-03", path)
        todo = sum(
            p.read_text(encoding="utf-8").count("TODO")
            for p in (path / "src").rglob("*.py")
        )
        self.assertEqual(todo, 6)
        path2 = self.dir / "t4d1"
        fixtures.materialize_fixture("T4-D-01", path2)
        lines = sum(
            len(p.read_text(encoding="utf-8").splitlines())
            for p in sorted((path2 / "src").glob("*.js"))
        )
        self.assertEqual(lines, 11)
        path3 = self.dir / "t4h1"
        fixtures.materialize_fixture("T4-H-01", path3)
        res = subprocess.run(
            ["node", "--test"], cwd=path3, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stdout, r"pass 5\b")
        meta = fixtures.FIXTURE_META["T5-H-03"]
        self.assertEqual(meta["section_count"], 12)
        self.assertEqual(len(set(meta["markers"])), 12)
        self.assertEqual(len(set(meta["values"])), 12)
        path4 = self.dir / "t5h3"
        fixtures.materialize_fixture("T5-H-03", path4)
        notes = sorted((path4 / "notes").glob("section-*.txt"))
        self.assertEqual(len(notes), 12)
        for marker, value in zip(meta["markers"], meta["values"]):
            text = (path4 / "notes" / f"{marker.lower()}.txt").read_text(encoding="utf-8")
            self.assertIn(marker, text)
            self.assertIn(value, text)

    def test_materialize_scratch_and_metadata(self):
        dest = self.dir / "t1d2"
        meta = fixtures.materialize_fixture("T1-D-02", dest)
        self.assertEqual(meta["task_id"], "T1-D-02")
        self.assertFalse(meta["git"])
        self.assertEqual(meta["files"], [])
        self.assertEqual(list(dest.iterdir()), [])
        meta2 = fixtures.materialize_fixture("T1-D-01", self.dir / "t1d1")
        self.assertEqual(meta2["port"], 8080)
        self.assertEqual(meta2["http_url"], "http://127.0.0.1:8080/")
        meta3 = fixtures.materialize_fixture("T1-H-01", self.dir / "t1h1")
        self.assertIn("settings.ini", meta3["files"])

    def test_materialize_git_clean_and_deterministic(self):
        a = self.dir / "a"
        b = self.dir / "b"
        m1 = fixtures.materialize_fixture("T4-D-01", a)
        m2 = fixtures.materialize_fixture("T4-D-01", b)
        self.assertTrue(m1["git"])
        self.assertEqual(m1["files"], m2["files"])
        for rel in m1["files"]:
            self.assertEqual((a / rel).read_bytes(), (b / rel).read_bytes(), rel)
        def git(cwd, *args):
            r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.strip()
        self.assertEqual(git(a, "rev-parse", "HEAD"), git(b, "rev-parse", "HEAD"))
        self.assertEqual(git(a, "status", "--porcelain"), "")
        self.assertEqual(git(a, "branch", "--show-current"), "main")

    def test_t5h02_branches_and_conflict(self):
        dest = self.dir / "t5h02"
        meta = fixtures.materialize_fixture("T5-H-02", dest)
        self.assertTrue(meta["git"])
        def git(cwd, *args):
            r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.strip()
        branches = set(git(dest, "branch", "--format=%(refname:short)").splitlines())
        self.assertTrue({"main", "feature/build", "feature/minor"} <= branches)
        build = git(dest, "show", "feature/build:src/version.js")
        minor = git(dest, "show", "feature/minor:src/version.js")
        self.assertIn("1.0.0-build", build)
        self.assertIn("1.1.0", minor)
        self.assertIn("1.0.0", git(dest, "show", "main:src/version.js"))
        self.assertEqual(git(dest, "status", "--porcelain"), "")
        # Merging minor into build must conflict on src/version.js.
        git(dest, "checkout", "-q", "feature/build")
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(dest),
            "GIT_AUTHOR_NAME": "Fixture Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
        r = subprocess.run(
            ["git", "-C", str(dest), "merge", "--no-commit", "feature/minor"],
            capture_output=True, text=True, env=env,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("CONFLICT", r.stdout + r.stderr)

    def test_reset_restores_and_clears(self):
        dest = self.dir / "reset"
        fixtures.materialize_fixture("T2-D-01", dest)
        (dest / "junk.txt").write_text("junk", encoding="utf-8")
        (dest / "app" / "collect.py").write_text("broken\n", encoding="utf-8")
        meta = fixtures.reset_fixture("T2-D-01", dest)
        self.assertEqual(meta["files"], sorted(fixtures.FIXTURE_FILES["T2-D-01"]))
        self.assertFalse((dest / "junk.txt").exists())
        self.assertEqual(
            (dest / "app" / "collect.py").read_text(encoding="utf-8"),
            fixtures.FIXTURE_FILES["T2-D-01"]["app/collect.py"],
        )
        with self.assertRaises(ValueError):
            fixtures.reset_fixture("T9-X-99", self.dir / "other")
        git_dest = self.dir / "gitreset"
        fixtures.materialize_fixture("T4-D-02", git_dest)
        (git_dest / "site" / "index.html").write_text("changed", encoding="utf-8")
        fixtures.reset_fixture("T4-D-02", git_dest)
        r = subprocess.run(
            ["git", "-C", str(git_dest), "status", "--porcelain"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.stdout, "")
        unsafe = Path.home()
        with self.assertRaises(ValueError):
            fixtures.reset_fixture("T4-D-02", unsafe)

    def test_port_helpers(self):
        self.assertTrue(fixtures.port_is_free(8080) in (True, False))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            s.listen(1)
            self.assertFalse(fixtures.port_is_free(port))
        self.assertTrue(fixtures.wait_port_free(port, timeout_s=1.0))
        self.assertEqual(fixtures.find_free_port(preferred=port), port)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
            held.bind(("127.0.0.1", 0))
            held.listen(1)
            held_port = held.getsockname()[1]
            alt = fixtures.find_free_port(preferred=held_port)
            self.assertNotEqual(alt, held_port)
            self.assertGreater(alt, 0)

    def test_port_8080_tasks_metadata(self):
        for tid in fixtures.SERVER_TASKS:
            self.assertEqual(fixtures.FIXTURE_META[tid]["port"], 8080)
            self.assertTrue(fixtures.FIXTURE_META[tid]["http_url"].startswith("http://127.0.0.1:8080"))


if __name__ == "__main__":
    unittest.main()
