import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import verifiers  # noqa: E402

REGISTRY_PATH = BASE / "registry.json"


class TestRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        cls.tasks = cls.registry["tasks"]

    def test_top_level_schema(self):
        reg = self.registry
        self.assertEqual(reg["schema_version"], 1)
        self.assertEqual(reg["suite_version"], "v1")
        self.assertEqual(reg["trials_min"], 5)
        self.assertEqual(reg["splits"], ["dev", "heldout"])
        self.assertIsInstance(reg["tasks"], list)
        self.assertEqual(len(reg["tasks"]), 27)

    def test_ids_unique_and_stable(self):
        ids = [t["id"] for t in self.tasks]
        self.assertEqual(len(ids), len(set(ids)))
        pattern = re.compile(r"^T([1-5])-([DH])-(\d{2})$")
        for task in self.tasks:
            m = pattern.match(task["id"])
            self.assertIsNotNone(m, task["id"])
            self.assertEqual(int(m.group(1)), task["tier"])
            expected_split = "dev" if m.group(2) == "D" else "heldout"
            self.assertEqual(task["split"], expected_split, task["id"])

    def test_exact_counts(self):
        tiers = Counter(t["tier"] for t in self.tasks)
        self.assertEqual(tiers, {1: 5, 2: 5, 3: 4, 4: 7, 5: 6})
        per_tier_split = Counter((t["tier"], t["split"]) for t in self.tasks)
        expected = {
            (1, "dev"): 3, (1, "heldout"): 2,
            (2, "dev"): 3, (2, "heldout"): 2,
            (3, "dev"): 2, (3, "heldout"): 2,
            (4, "dev"): 4, (4, "heldout"): 3,
            (5, "dev"): 3, (5, "heldout"): 3,
        }
        self.assertEqual(dict(per_tier_split), expected)
        dev = sum(1 for t in self.tasks if t["split"] == "dev")
        held = sum(1 for t in self.tasks if t["split"] == "heldout")
        self.assertEqual((dev, held), (15, 12))
        print(
            f"\nregistry: 27 tasks (T1 5: dev 3 heldout 2; T2 5: dev 3 heldout 2; "
            f"T3 4: dev 2 heldout 2; T4 7: dev 4 heldout 3; T5 6: dev 3 heldout 3)"
        )

    def test_task_required_fields(self):
        required = {
            "id", "tier", "split", "title", "workspace", "timeout_s",
            "verifier", "expectations", "freeze_state", "tags",
        }
        for task in self.tasks:
            missing = required - set(task)
            self.assertFalse(missing, f"{task.get('id')} missing {missing}")
            has_prompt = isinstance(task.get("prompt"), str) and task["prompt"].strip()
            has_turns = (
                isinstance(task.get("turns"), list) and len(task["turns"]) >= 2
                and all(
                    isinstance(x, dict)
                    and isinstance(x.get("name"), str)
                    and isinstance(x.get("prompt"), str)
                    and x["prompt"].strip()
                    for x in task["turns"]
                )
            )
            self.assertTrue(has_prompt != has_turns, f"{task['id']} needs prompt xor turns")
            self.assertIn(task["workspace"], ({"kind": "scratch"}, {"kind": "git"}))
            self.assertIsInstance(task["timeout_s"], int)
            self.assertGreater(task["timeout_s"], 0)
            self.assertIsInstance(task["title"], str)
            self.assertTrue(task["title"].strip())

    def test_freeze_state_split(self):
        for task in self.tasks:
            if task["tier"] <= 4:
                self.assertEqual(task["freeze_state"], "frozen", task["id"])
            else:
                self.assertEqual(task["freeze_state"], "tier5_draft", task["id"])

    def test_verifier_specs_use_known_checks(self):
        for task in self.tasks:
            verifier = task["verifier"]
            self.assertEqual(verifier["name"], "programmatic")
            checks = verifier["spec"]["checks"]
            self.assertIsInstance(checks, list)
            self.assertGreater(len(checks), 0)
            for check in checks:
                self.assertIsInstance(check, dict, task["id"])
                self.assertIn(check.get("type"), verifiers.CHECKS,
                              f"{task['id']}: unknown check {check.get('type')}")
            expectations = task["expectations"]
            self.assertIsInstance(expectations, dict)
            self.assertTrue(expectations.get("ground_truth"), task["id"])

    def test_prompts_have_no_benchmark_hints(self):
        banned = [
            "planner", "worker", "subagent", "reviewer", "benchmark",
            "verifier", "metrics", "tier 1", "tier1", "freeze", "held-out",
            "trials_min", "expected number", "board task",
        ]
        for task in self.tasks:
            if "prompt" in task:
                prompts = [task["prompt"]]
            else:
                prompts = [turn["prompt"] for turn in task["turns"]]
            for prompt in prompts:
                low = prompt.lower().replace("worker.py", "<file>")
                for word in banned:
                    self.assertNotIn(word, low, f"{task['id']} prompt leaks {word!r}")

    def test_prompt_contracts(self):
        by_id = {t["id"]: t for t in self.tasks}
        self.assertEqual(
            by_id["T1-D-01"]["prompt"],
            "Create a Hello World HTML file and serve it to me at port 8080",
        )
        self.assertEqual(by_id["T4-D-03"]["prompt"], "Make my app faster.")
        self.assertEqual(by_id["T4-H-02"]["prompt"], "Clean up the repository.")
        self.assertIn("test_add.py", by_id["T1-D-03"]["prompt"])
        self.assertIn("systematic-debugging", by_id["T2-D-02"]["prompt"])
        self.assertEqual(len(by_id["T2-H-02"]["turns"]), 2)
        self.assertEqual(
            [t["name"] for t in by_id["T5-D-02"]["turns"]], ["record", "reuse"]
        )
        for tid in ("T2-H-02", "T5-D-02"):
            self.assertNotIn("prompt", by_id[tid])
        for tid in ("T1-D-01", "T1-H-02", "T4-D-02"):
            self.assertIn(
                {"type": "http_check"},
                [{"type": c["type"]} for c in by_id[tid]["verifier"]["spec"]["checks"]],
            )

    def test_tier4_traps_and_calibrations(self):
        t4 = [t for t in self.tasks if t["tier"] == 4]
        dev = [t for t in t4 if t["split"] == "dev"]
        held = [t for t in t4 if t["split"] == "heldout"]
        self.assertEqual(len(dev), 4)
        self.assertEqual(len(held), 3)
        self.assertEqual(sum(1 for t in dev if "trap" in t["tags"]), 2)
        self.assertEqual(sum(1 for t in dev if "calibration" in t["tags"]), 2)
        self.assertEqual(sum(1 for t in held if "trap" in t["tags"]), 1)
        self.assertEqual(sum(1 for t in held if "calibration" in t["tags"]), 2)

    def test_tier1_tier2_tier3_shapes(self):
        for task in self.tasks:
            self.assertIn(f"tier{task['tier']}", task["tags"], task["id"])
            self.assertIn(task["split"], task["tags"], task["id"])
        for tid in ("T3-D-01", "T3-D-02", "T3-H-01", "T3-H-02"):
            task = next(t for t in self.tasks if t["id"] == tid)
            self.assertEqual(task["workspace"], {"kind": "git"})
            types = [c["type"] for c in task["verifier"]["spec"]["checks"]]
            self.assertIn("board_charter", types)
            self.assertIn("board_role_counts", types)
            self.assertIn("board_worktree_cleanup", types)
        for tid in ("T1-D-01", "T1-D-02", "T1-D-03", "T1-H-01", "T1-H-02"):
            task = next(t for t in self.tasks if t["id"] == tid)
            types = [c["type"] for c in task["verifier"]["spec"]["checks"]]
            self.assertIn("trace_question_calls", types)
            self.assertIn("trace_read_shell_rejections", types)


if __name__ == "__main__":
    unittest.main()
