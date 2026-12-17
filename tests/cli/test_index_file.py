"""`record` keeps a compact index beside the state: what the agent rereads after a context
reset, and what a subagent reads, instead of the whole JSON."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
SOURCE_TEXT = "The butler left at nine. The gardener stayed late, or so he said.\n"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "--project", str(REPO_ROOT), "run", "reasoning-graph", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
    )


def edge(source: str, target: str, edge_type: str, **extra: object) -> dict:
    return {"from": source, "to": target, "type": edge_type, **extra}


STORY_PATCH = {
    "nodes": [
        {"id": "O1", "type": "observation", "text": "The butler left at nine", "source": "problem.md", "quote": "The butler left at nine", "prior": 0.95},
        {"id": "O2", "type": "observation", "text": "The gardener says he stayed late", "source": "problem.md", "quote": "stayed late, or so he said", "prior": 0.6},
        {"id": "T1", "type": "test", "text": "Check the greenhouse log"},
        {"id": "O3", "type": "observation", "text": "The log shows the gardener at ten", "source": "greenhouse log"},
        {"id": "H1", "type": "hypothesis", "text": "The gardener did it", "prior": 0.7, "note": "Only his word so far"},
        {"id": "H2", "type": "hypothesis", "text": "The butler did it", "prior": 0.5},
        {"id": "H3", "type": "hypothesis", "text": "The gardener was in the house at ten"},
        {"id": "T2", "type": "test", "text": "Ask the cook"},
        {"id": "T3", "type": "test", "text": "Compare dental records", "not_run": "The case file has none"},
        {"id": "C1", "type": "constraint", "text": "Name one person", "source": "user prompt"},
        {"id": "CS1", "type": "hypothesis", "text": "The gardener"},
    ],
    "edges": [
        edge("T1", "O3", "yields"),
        edge("O3", "H3", "premise_of"),
        edge("O2", "H1", "supports"),
        edge("O3", "H1", "supports"),
        edge("O1", "H2", "contradicts", likelihood_ratio=0.2, note="Nine is before the theft"),
        edge("O2", "H2", "contradicts", likelihood_ratio=0.5),
        edge("O3", "H2", "supports", likelihood_ratio=2),
        {"from": "H1", "to": "CS1", "type": "premise_of"},
        edge("CS1", "G1", "answers", answer_kind="exact_answer"),
    ],
    "factors": [{"id": "F1", "edges": ["O2-H1", "O3-H1"], "likelihood_ratio": 3, "note": "Both place him on site"}],
}


class IndexFileTests(unittest.TestCase):
    def ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)

    def start(self, tmp_dir: str) -> Path:
        state_path = Path(tmp_dir) / "state.json"
        Path(tmp_dir, "problem.md").write_text(SOURCE_TEXT, encoding="utf-8")
        self.ok(run_cli("init", "--goal", "Who did it?", "-o", str(state_path)))
        self.ok(self.record(state_path, STORY_PATCH))
        return state_path

    def record(self, state_path: Path, patch: dict, *extra: str) -> subprocess.CompletedProcess[str]:
        patch_path = state_path.with_name("patch.json")
        patch_path.write_text(json.dumps(patch), encoding="utf-8")
        return run_cli("record", str(state_path), "--patch", str(patch_path), *extra)

    def index(self, state_path: Path) -> str:
        return state_path.with_suffix(".index.md").read_text(encoding="utf-8")

    def test_record_refreshes_the_index_beside_the_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.assertEqual(state_path.with_suffix(".index.md").name, "state.index.md")
            self.assertNotIn("The cook saw nothing", self.index(state_path))

            self.ok(self.record(state_path, {
                "nodes": [{"id": "O4", "type": "observation", "text": "The cook saw nothing", "source": "interview"}],
                "edges": [edge("T2", "O4", "yields")],
            }))

            index = self.index(state_path)
            self.assertIn("- O4 observation: The cook saw nothing [interview]", index)

    def test_goals_come_first_then_what_is_open_then_the_rest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            lines = self.index(self.start(tmp_dir)).splitlines()

            def line_of(text: str) -> int:
                return next(number for number, line in enumerate(lines) if line.startswith(text))

            goal = line_of("- G1 goal: Who did it?")
            open_section, nodes_section, edges_section = line_of("## Open"), line_of("## Nodes"), line_of("## Edges")
            self.assertLess(goal, open_section)
            self.assertLess(open_section, nodes_section)
            self.assertLess(nodes_section, edges_section)

            open_lines = lines[open_section + 1:nodes_section]
            self.assertEqual([line for line in open_lines if line], [
                "- H1 hypothesis (prior 0.7): The gardener did it | note: Only his word so far",
                "- H2 hypothesis: The butler did it",
                "- T2 test (no result): Ask the cook",
                "- T3 test (not run: The case file has none): Compare dental records",
            ])
            # A hypothesis that rests on premises and a test with a result are settled.
            settled = lines[nodes_section + 1:edges_section]
            self.assertIn("- H3 hypothesis: The gardener was in the house at ten", settled)
            self.assertIn("- T1 test: Check the greenhouse log", settled)

    def test_index_shows_priors_and_ratios_only_where_they_depart_from_the_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            index = self.index(state_path)

            self.assertIn("- O1 observation: The butler left at nine [problem.md]", index)
            self.assertIn("- O2 observation (prior 0.6): The gardener says he stayed late [problem.md]", index)
            self.assertIn("- H2 hypothesis: The butler did it", index)
            self.assertIn("- C1 constraint: Name one person [user prompt]", index)
            self.assertIn("- CS1 hypothesis: The gardener", index)
            self.assertIn("- CS1 -answers(exact_answer)-> G1", index)
            self.assertIn("- O1 -contradicts(lr 0.2)-> H2 | note: Nine is before the theft", index)
            self.assertIn("- O2 -contradicts-> H2\n", index)
            self.assertIn("- O3 -supports-> H2\n", index)
            self.assertIn("- O2 -supports-> H1", index)
            self.assertIn("- H1 -premise_of-> CS1\n", index)
            self.assertIn("- F1 [O2-H1, O3-H1] lr 3 | note: Both place him on site", index)

            self.ok(self.record(state_path, {
                "edges": [edge("O1", "H3", "premise_of")],
                "factors": [{"id": "F2", "edges": ["O1-H3", "O3-H3"], "joint_probability": 0.85, "note": "Same shift"}],
            }))
            self.assertIn("- F2 [O1-H3, O3-H3] joint 0.85 | note: Same shift", self.index(state_path))

    def test_index_preserves_high_precision_priors_without_rounding_to_invalid_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.ok(self.record(state_path, {
                "nodes": [{"id": "H4", "type": "hypothesis", "text": "Near-certain claim", "prior": 0.9999999}],
            }))
            index = self.index(state_path)
            self.assertIn("- H4 hypothesis (prior 0.9999999): Near-certain claim", index)
            self.assertNotIn("(prior 1)", index)

    def test_index_holds_no_quotes_and_no_computed_belief(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            index = self.index(self.start(tmp_dir))

            self.assertNotIn("or so he said", index)
            self.assertNotIn("belief", index)
            self.assertNotIn("%", index)
            self.assertNotIn("÷", index)

    def test_index_is_much_smaller_than_the_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.assertLess(len(self.index(state_path)), len(state_path.read_text(encoding="utf-8")) / 2)

    def test_refresh_rewrites_the_index_after_a_hand_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            next(node for node in state["nodes"] if node["id"] == "H2")["text"] = "The butler had help"
            state_path.write_text(json.dumps(state), encoding="utf-8")

            self.ok(run_cli("refresh", str(state_path)))

            self.assertIn("- H2 hypothesis: The butler had help", self.index(state_path))

    def test_index_follows_the_output_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            before = self.index(state_path)
            note = {"update_nodes": [{"id": "H2", "set": {"note": "No motive"}}]}

            self.ok(self.record(state_path, note, "-o", str(Path(tmp_dir) / "next.json")))
            self.assertIn("No motive", Path(tmp_dir, "next.index.md").read_text(encoding="utf-8"))
            self.assertEqual(self.index(state_path), before)

            self.ok(self.record(state_path, note, "-o", "-"))
            self.assertEqual(sorted(path.name for path in Path(tmp_dir).glob("*.index.md")), ["next.index.md", "state.index.md"])


if __name__ == "__main__":
    unittest.main()
