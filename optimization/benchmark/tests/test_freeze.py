import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import freeze  # noqa: E402


class TestFreeze(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name in ("registry.json", "fixtures.py", "verifiers.py"):
            shutil.copy2(BASE / name, self.dir / name)

    def tearDown(self):
        self.tmp.cleanup()

    def paths(self):
        return {
            "registry_path": self.dir / "registry.json",
            "fixtures_path": self.dir / "fixtures.py",
            "verifier_path": self.dir / "verifiers.py",
            "freeze_path": self.dir / "freeze.json",
        }

    def write_manifest(self):
        return freeze.write_freeze(
            [1, 2, 3, 4], frozen_at="2026-01-02T03:04:05Z", **self.paths()
        )

    def test_parse_tiers(self):
        self.assertEqual(freeze.parse_tiers("1-4"), [1, 2, 3, 4])
        self.assertEqual(freeze.parse_tiers(["1", "3-4"]), [1, 3, 4])
        self.assertEqual(freeze.parse_tiers("1,2,3,4"), [1, 2, 3, 4])
        self.assertEqual(freeze.parse_tiers(None), [1, 2, 3, 4])
        with self.assertRaises(ValueError):
            freeze.parse_tiers("4-1")
        with self.assertRaises(ValueError):
            freeze.parse_tiers(" , ")

    def test_write_and_verify_ok(self):
        manifest = self.write_manifest()
        self.assertEqual(manifest["frozen_tiers"], [1, 2, 3, 4])
        self.assertEqual(manifest["suite_version"], "v1")
        self.assertEqual(manifest["frozen_at"], "2026-01-02T03:04:05Z")
        for key in freeze.HASH_FIELDS:
            self.assertRegex(manifest[key], r"^[0-9a-f]{64}$")
        report = freeze.verify_freeze(**self.paths())
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["frozen_tiers"], [1, 2, 3, 4])
        self.assertEqual(report["actual"], report["expected"])

    def test_tamper_frozen_task_fails(self):
        self.write_manifest()
        reg_path = self.dir / "registry.json"
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        task = next(t for t in reg["tasks"] if t["id"] == "T1-D-01")
        task["prompt"] = task["prompt"] + " Please."
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        joined = " ".join(report["errors"])
        self.assertIn("task_sha256 mismatch", joined)
        self.assertIn("prompt_sha256 mismatch", joined)

    def test_tamper_tier4_task_fails(self):
        self.write_manifest()
        reg_path = self.dir / "registry.json"
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        task = next(t for t in reg["tasks"] if t["id"] == "T4-H-02")
        task["title"] = "Changed title"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        self.assertTrue(any("task_sha256 mismatch" in e for e in report["errors"]))

    def test_tamper_tier5_draft_is_allowed(self):
        self.write_manifest()
        reg_path = self.dir / "registry.json"
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        task = next(t for t in reg["tasks"] if t["id"] == "T5-D-01")
        task["prompt"] = task["prompt"] + " (drafted)"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["actual"]["task_sha256"], report["expected"]["task_sha256"])

    def test_frozen_task_needs_frozen_state(self):
        self.write_manifest()
        reg_path = self.dir / "registry.json"
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        task = next(t for t in reg["tasks"] if t["id"] == "T2-H-02")
        task["freeze_state"] = "tier5_draft"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        self.assertTrue(any("freeze_state" in e for e in report["errors"]))

    def test_tamper_fixtures_and_verifier_fail(self):
        self.write_manifest()
        fp = self.dir / "fixtures.py"
        fp.write_text(fp.read_text(encoding="utf-8") + "\n# tweak\n", encoding="utf-8")
        vp = self.dir / "verifiers.py"
        vp.write_text(vp.read_text(encoding="utf-8") + "\n# tweak\n", encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        joined = " ".join(report["errors"])
        self.assertIn("fixtures_sha256 mismatch", joined)
        self.assertIn("verifier_sha256 mismatch", joined)

    def test_missing_or_bad_manifest_fails(self):
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        self.assertIn("missing freeze manifest", " ".join(report["errors"]))
        (self.dir / "freeze.json").write_text("{not json", encoding="utf-8")
        report = freeze.verify_freeze(**self.paths())
        self.assertFalse(report["ok"])
        self.assertIn("cannot parse freeze manifest", " ".join(report["errors"]))

    def test_cli_cannot_freeze_tier5(self):
        proc = subprocess.run(
            [
                sys.executable, str(BASE / "freeze.py"),
                "--freeze-tiers", "1-5",
                "--registry", str(self.dir / "registry.json"),
                "--fixtures", str(self.dir / "fixtures.py"),
                "--verifier", str(self.dir / "verifiers.py"),
                "--freeze", str(self.dir / "freeze.json"),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("tier 5 is draft", proc.stderr)
        self.assertFalse((self.dir / "freeze.json").exists())

    def test_cli_freeze_and_verify(self):
        paths = self.paths()
        cmd = [
            sys.executable, str(BASE / "freeze.py"),
            "--registry", str(paths["registry_path"]),
            "--fixtures", str(paths["fixtures_path"]),
            "--verifier", str(paths["verifier_path"]),
            "--freeze", str(paths["freeze_path"]),
        ]
        p1 = subprocess.run(cmd + ["--freeze-tiers", "1-4", "--frozen-at", "2026-01-01T00:00:00Z"],
                            capture_output=True, text=True)
        self.assertEqual(p1.returncode, 0, p1.stderr)
        manifest = json.loads(p1.stdout)
        self.assertEqual(manifest["frozen_tiers"], [1, 2, 3, 4])
        p2 = subprocess.run(cmd + ["--verify"], capture_output=True, text=True)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        self.assertIn("FREEZE OK", p2.stdout)
        self.assertIn(manifest["task_sha256"], p2.stdout)
        reg_path = paths["registry_path"]
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        reg["tasks"][0]["title"] += "!"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        p3 = subprocess.run(cmd + ["--verify"], capture_output=True, text=True)
        self.assertEqual(p3.returncode, 1)
        self.assertIn("FREEZE DRIFT", p3.stdout)
        self.assertIn("task_sha256 mismatch", p3.stdout)

    def test_repo_manifest_verifies_tiers_1_to_4(self):
        real = freeze.verify_freeze()
        self.assertTrue(real["ok"], real["errors"])
        self.assertEqual(real["frozen_tiers"], [1, 2, 3, 4])
        manifest = json.loads((BASE / "freeze.json").read_text(encoding="utf-8"))
        self.assertNotIn(5, manifest["frozen_tiers"])


if __name__ == "__main__":
    unittest.main()
