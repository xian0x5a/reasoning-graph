"""Checks on a claimed answer, learned from the Spooky Manor run: unanswered goals,
answer-to-candidate matching, and strict test results. `audit` runs them once
`summary.answer` is set."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "valid" / "reasoning-graph-strict-good.json"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "--project", str(REPO_ROOT), "run", "reasoning-graph", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
    )


def write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


ROOM_SEED = {
    "nodes": [
        {"id": "E1", "type": "observation", "text": "Room 1 shows eight windows with tinted panes", "source": "room page"},
        {"id": "A1", "type": "hypothesis", "text": "The panes are Braille cells", "prior": 0.5},
        {"id": "T1", "type": "test", "text": "Decode the panes as Braille and probe the URL"},
    ],
    "edges": [
        {"from": "E1", "to": "A1", "type": "supports", "likelihood_ratio": 2},
        {"from": "A1", "to": "T1", "type": "prompts"},
    ],
}

ROOM_ONE_SOLVED = {
    "nodes": [
        {"id": "E2", "type": "observation", "text": "Braille decode reads TWOSIGNS and the URL returns 200", "source": "probe", "prior": 0.95},
        {"id": "CS1", "type": "hypothesis", "text": "TwoSigns"},
        {"id": "G2", "type": "goal", "text": "Find the next URL path under /TwoSigns/"},
        {"id": "E3", "type": "observation", "text": "Room 2 shows a waveform image", "source": "room page"},
        {"id": "A2", "type": "hypothesis", "text": "The waveform encodes 5-bit characters", "prior": 0.5},
        {"id": "T2", "type": "test", "text": "Decode the waveform and probe the URL"},
    ],
    "edges": [
        {"from": "T1", "to": "E2", "type": "yields"},
        {"from": "E2", "to": "CS1", "type": "premise_of"},
        {"from": "CS1", "to": "G1", "type": "answers", "answer_kind": "exact_answer"},
        {"from": "G1", "to": "G2", "type": "requires"},
        {"from": "E3", "to": "A2", "type": "supports", "likelihood_ratio": 1.5},
        {"from": "A2", "to": "T2", "type": "prompts"},
    ],
    "answer": "CS1",
}


class SpookyManorFlow(unittest.TestCase):
    """Drive a two-room trail up to the room 2 decode, with room 1 claimed as the answer."""

    def start_trail(self, tmp_dir: str) -> Path:
        state_path = Path(tmp_dir) / "state.json"
        self.assertEqual(run_cli("init", "--goal", "Find the URL path into the manor", "-o", str(state_path)).returncode, 0)
        self.ok(self.record(tmp_dir, state_path, "room1", ROOM_SEED))
        self.ok(self.record(tmp_dir, state_path, "room2", ROOM_ONE_SOLVED))
        return state_path

    def ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)

    def record(self, tmp_dir: str, state_path: Path, name: str, patch: dict) -> subprocess.CompletedProcess[str]:
        return run_cli("record", str(state_path), "--patch", str(write_json(Path(tmp_dir) / f"{name}.json", patch)))


class UnansweredGoalTests(SpookyManorFlow):
    PROFILE_ONLY = {
        "nodes": [{"id": "E4", "type": "observation", "text": "Spectral profile shows 20 tracks", "source": "fft"}],
        "edges": [{"from": "T2", "to": "E4", "type": "yields"}],
    }

    def test_answer_fails_while_an_accepted_goal_is_unanswered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start_trail(tmp_dir)
            self.ok(self.record(tmp_dir, state_path, "profile", self.PROFILE_ONLY))

            audit = run_cli("audit", str(state_path))

            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("accepted goal G2", audit.stderr)
            self.assertIn("unanswered", audit.stderr)

            self.ok(self.record(tmp_dir, state_path, "withdraw", {"answer": ""}))
            self.ok(run_cli("audit", str(state_path)))

    def test_parent_goal_is_not_answered_until_required_sub_goal_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start_trail(tmp_dir)
            self.ok(self.record(tmp_dir, state_path, "profile", self.PROFILE_ONLY))
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["goal_policy"] = {"accepted_goals": ["G1"]}
            write_json(state_path, state)

            audit = run_cli("audit", str(state_path))

            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("accepted goal G1", audit.stderr)
            self.assertIn("requires unanswered goal G2", audit.stderr)

    def test_optional_goal_does_not_block_the_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start_trail(tmp_dir)
            self.ok(self.record(tmp_dir, state_path, "profile", self.PROFILE_ONLY))
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["goal_policy"] = {"optional_goals": ["G2"]}
            write_json(state_path, state)

            self.ok(run_cli("audit", str(state_path)))

    def test_goal_to_goal_edges_must_be_requires(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state = json.loads(FIXTURE.read_text(encoding="utf-8"))
            state["nodes"].append({"id": "G2", "type": "goal", "text": "Sub goal"})
            state["edges"].append({"from": "G1", "to": "G2", "type": "premise_of"})
            result = run_cli("audit", str(write_json(Path(tmp_dir) / "state.json", state)))

            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("goal -> goal must use requires", result.stderr)


class StrictTestResultTests(SpookyManorFlow):
    def test_record_rejects_a_hypothesis_as_a_test_result(self) -> None:
        # A conclusion drawn from a probe is not what was seen; the observation must be recorded first.
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start_trail(tmp_dir)
            result = self.record(tmp_dir, state_path, "conclusion", {
                "nodes": [{"id": "H1", "type": "hypothesis", "text": "The tracks are not ITA2", "prior": 0.9}],
                "edges": [
                    {"from": "T2", "to": "H1", "type": "yields"},
                    {"from": "H1", "to": "A2", "type": "contradicts", "likelihood_ratio": 0.3},
                ],
            })

            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("yields must connect a test to the observation of its result", result.stderr)


class GroundedPathTests(unittest.TestCase):
    """A claimed answer needs a candidate that rests on observations,
    not on hand-set scores on the claims under it."""

    def ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)

    def recorded_state(self, tmp_dir: str, nodes: list[dict], edges: list[dict], candidate_prior: float | None = None) -> Path:
        state_path = Path(tmp_dir) / "state.json"
        self.ok(run_cli("init", "--goal", "Explain the failure", "-o", str(state_path)))
        patch = {
            "answer": "CS1",
            "nodes": [
                {"id": "T1", "type": "test", "text": "Probe the system"},
                {"id": "O1", "type": "observation", "text": "Probe output", "source": "probe", "prior": 0.95},
                {"id": "CS1", "type": "hypothesis", "text": "Root cause"}
                | ({"prior": candidate_prior} if candidate_prior is not None else {}),
                *nodes,
            ],
            "edges": [
                {"from": "T1", "to": "O1", "type": "yields"},
                {"from": "CS1", "to": "G1", "type": "answers", "answer_kind": "exact_answer"},
                *edges,
            ],
        }
        self.ok(run_cli("record", str(state_path), "--patch", str(write_json(Path(tmp_dir) / "record.json", patch))))
        return state_path

    def audit(self, state_path: Path) -> subprocess.CompletedProcess[str]:
        return run_cli("audit", str(state_path))

    @staticmethod
    def hypothesis(node_id: str, prior: float | None = None) -> dict:
        node = {"id": node_id, "type": "hypothesis", "text": f"Claim {node_id}"}
        if prior is not None:
            node["prior"] = prior
        return node

    @staticmethod
    def edge(source: str, target: str, edge_type: str, **extra: float) -> dict:
        return {"from": source, "to": target, "type": edge_type, **extra}

    def test_prior_only_hypothesis_fails_the_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(tmp_dir, [self.hypothesis("H1", 0.9)], [self.edge("H1", "CS1", "premise_of")])

            audit = self.audit(state_path)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("H1", audit.stderr)
            self.assertIn("grounded", audit.stderr)

    def test_prior_only_path_passes_once_the_claim_is_withdrawn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(tmp_dir, [self.hypothesis("H1", 0.9)], [self.edge("H1", "CS1", "premise_of")])
            patch_path = write_json(Path(tmp_dir) / "withdraw.json", {"answer": ""})
            self.ok(run_cli("record", str(state_path), "--patch", str(patch_path)))

            self.ok(self.audit(state_path))

    def test_prior_only_candidate_fails_the_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(tmp_dir, [], [], candidate_prior=0.9)

            audit = self.audit(state_path)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("CS1", audit.stderr)

    def test_contradiction_alone_does_not_ground_a_hypothesis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.9)],
                [self.edge("O1", "H1", "contradicts", likelihood_ratio=0.8), self.edge("H1", "CS1", "premise_of")],
            )
            audit = self.audit(state_path)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("H1", audit.stderr)

    def test_net_supporting_evidence_grounds_a_hypothesis_despite_a_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.5), {"id": "O2", "type": "observation", "text": "Odd log line", "source": "logs", "prior": 0.95}],
                [
                    self.edge("O1", "H1", "supports", likelihood_ratio=5),
                    self.edge("O2", "H1", "contradicts", likelihood_ratio=0.8),
                    self.edge("H1", "CS1", "premise_of"),
                ],
            )
            self.ok(self.audit(state_path))

    def test_elimination_recorded_as_support_grounds_the_survivor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.5), self.hypothesis("H2", 0.5)],
                [
                    self.edge("O1", "H2", "contradicts", likelihood_ratio=0.2),
                    self.edge("O1", "H1", "supports", likelihood_ratio=5),
                    self.edge("H1", "CS1", "premise_of"),
                ],
            )
            self.ok(self.audit(state_path))

    def test_premise_chain_is_grounded_only_when_every_premise_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            grounded = self.recorded_state(tmp_dir, [self.hypothesis("H1")], [self.edge("O1", "H1", "premise_of"), self.edge("H1", "CS1", "premise_of")])
            self.ok(self.audit(grounded))

        with tempfile.TemporaryDirectory() as tmp_dir:
            mixed = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H0", 0.9), self.hypothesis("H1")],
                [self.edge("O1", "H1", "premise_of"), self.edge("H0", "H1", "premise_of"), self.edge("H1", "CS1", "premise_of")],
            )
            audit = self.audit(mixed)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("H0", audit.stderr)

    def test_support_from_an_ungrounded_hypothesis_does_not_ground_its_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.5), self.hypothesis("H2", 0.9)],
                [self.edge("H2", "H1", "supports", likelihood_ratio=5), self.edge("H1", "CS1", "premise_of")],
            )
            audit = self.audit(state_path)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("H1", audit.stderr)

    def test_support_from_a_grounded_hypothesis_grounds_its_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.5), self.hypothesis("H2")],
                [self.edge("O1", "H2", "premise_of"), self.edge("H2", "H1", "supports", likelihood_ratio=5), self.edge("H1", "CS1", "premise_of")],
            )
            self.ok(self.audit(state_path))

    def test_contradiction_from_an_ungrounded_source_still_weighs_against_grounding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.recorded_state(
                tmp_dir,
                [self.hypothesis("H1", 0.9), self.hypothesis("H2", 0.5)],
                [
                    self.edge("O1", "H1", "supports", likelihood_ratio=2),
                    self.edge("H2", "H1", "contradicts", likelihood_ratio=0.2),
                    self.edge("H1", "CS1", "premise_of"),
                ],
            )
            audit = self.audit(state_path)
            self.assertEqual(audit.returncode, 1, audit.stdout)
            self.assertIn("H1", audit.stderr)

    def test_algebraically_balanced_evidence_fails_grounding(self) -> None:
        # log(10) + log(0.1) and log(10) + log(0.2) + log(0.5) leave positive float residuals (~4.4e-16)
        # that must not pass grounding.
        cases = [
            (
                "two-edge-cancel",
                [{"id": "O2", "type": "observation", "text": "Counter signal", "source": "logs"}],
                [
                    self.edge("O1", "H1", "supports", likelihood_ratio=10),
                    self.edge("O2", "H1", "contradicts", likelihood_ratio=0.1),
                ],
            ),
            (
                "three-edge-cancel",
                [
                    {"id": "O2", "type": "observation", "text": "Counter signal 1", "source": "logs"},
                    {"id": "O3", "type": "observation", "text": "Counter signal 2", "source": "logs"},
                ],
                [
                    self.edge("O1", "H1", "supports", likelihood_ratio=10),
                    self.edge("O2", "H1", "contradicts", likelihood_ratio=0.2),
                    self.edge("O3", "H1", "contradicts", likelihood_ratio=0.5),
                ],
            ),
        ]
        for label, extra_nodes, evidence_edges in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp_dir:
                state_path = self.recorded_state(
                    tmp_dir,
                    [self.hypothesis("H1", 0.5), *extra_nodes],
                    [*evidence_edges, self.edge("H1", "CS1", "premise_of")],
                )
                audit = self.audit(state_path)
                self.assertEqual(audit.returncode, 1, audit.stdout)
                self.assertIn("H1", audit.stderr)
                self.assertIn("grounded", audit.stderr)


if __name__ == "__main__":
    unittest.main()
