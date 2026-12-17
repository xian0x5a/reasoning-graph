"""answers-edge answer_kind and patch field contracts."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
FIXTURES = REPO_ROOT / "tests" / "fixtures"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "--project", str(REPO_ROOT), "run", "reasoning-graph", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
    )


def base_state() -> dict:
    return {
        "nodes": [
            {"id": "G1", "type": "goal", "text": "Find the exact answer"},
            {"id": "A1", "type": "hypothesis", "text": "Likely route", "prior": 0.5},
            {"id": "A2", "type": "hypothesis", "text": "Other route", "prior": 0.3},
            {"id": "CS1", "type": "hypothesis", "text": "Answer one"},
        ],
        "edges": [
            {"from": "A1", "to": "CS1", "type": "premise_of"},
            {"from": "CS1", "to": "G1", "type": "answers", "answer_kind": "exact_answer"},
        ],
    }


class ContractAlignmentTests(unittest.TestCase):
    def validate(self, state: dict) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "state.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            return run_cli("audit", str(state_path))

    def record(self, patch: dict) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "state.json"
            patch_path = Path(tmp_dir) / "patch.json"
            state_path.write_text(json.dumps(base_state()), encoding="utf-8")
            patch_path.write_text(json.dumps(patch), encoding="utf-8")
            return run_cli("record", str(state_path), "--patch", str(patch_path))

    # --- answer_kind ---

    def test_answers_edge_without_answer_kind_is_rejected(self) -> None:
        state = base_state()
        del state["edges"][1]["answer_kind"]
        result = self.validate(state)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("answer_kind", result.stderr)

        patched = self.record({
            "nodes": [{"id": "CS2", "type": "hypothesis", "text": "Answer two", "prior": 0.3}],
            "edges": [{"from": "CS2", "to": "G1", "type": "answers"}],
        })
        self.assertEqual(patched.returncode, 1, patched.stdout)
        self.assertIn("answer_kind", patched.stderr)

    # --- patch fields ---

    def test_patch_rejects_unimplemented_or_ambiguous_fields(self) -> None:
        factor = {"id": "F1", "edges": ["A1-A2", "A2-CS1"], "likelihood_ratio": 3, "note": "Shared source."}
        rejected_patches = {
            "outcome-alias": {"stop_reason": "done", "stop_outcome": "user_stopped", "outcome": "solved"},
            "factors-and-update-factors": {"factors": [factor], "update_factors": [factor]},
            "decorative-updated-nodes": {"updated_nodes": [{"id": "A1", "fields": ["prior"]}]},
            "unknown-field": {"notes": "free text"},
        }
        for label, patch in rejected_patches.items():
            with self.subTest(patch=label):
                result = self.record(patch)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("error: schema $", result.stderr)


if __name__ == "__main__":
    unittest.main()
