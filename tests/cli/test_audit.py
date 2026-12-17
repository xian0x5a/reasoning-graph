"""`audit` is the one read-only check: the graph, every quote, and the claimed answer.

`stop` wrote a certificate and locked the state behind it. In the resume loop that lock
cost 38 refused writes and 23 hand edits, and the certificate guarded an accuracy gate that no
longer exists. The claim is now `summary.answer`, and its status is computed on demand."""

import html
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
SOURCE_TEXT = "The gardener signed in at nine. The butler had the key.\n"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "--project", str(REPO_ROOT), "run", "reasoning-graph", *args],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
    )


def edge(source: str, target: str, edge_type: str, **extra: int) -> dict:
    return {"from": source, "to": target, "type": edge_type, **extra}


def candidate(node_id: str, text: str) -> dict:
    return {"id": node_id, "type": "hypothesis", "text": text}


# CS1 rests on a quoted observation. CS2 rests on nothing.
STORY_PATCH = {
    "nodes": [
        {"id": "O1", "type": "observation", "text": "The gardener signed in at nine", "source": "problem.md", "quote": "The gardener signed in at nine"},
        candidate("CS1", "The gardener"),
        candidate("CS2", "The butler"),
    ],
    "edges": [edge("O1", "CS1", "premise_of"), edge("CS1", "G1", "answers", answer_kind="exact_answer"), edge("CS2", "G1", "answers", answer_kind="exact_answer")],
}


class AuditCase(unittest.TestCase):
    def ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)

    def fails(self, result: subprocess.CompletedProcess[str], *expected: str) -> None:
        self.assertEqual(result.returncode, 1, result.stdout)
        for text in expected:
            self.assertIn(text, result.stderr)

    def start(self, tmp_dir: str, answer: str | None = None) -> Path:
        state_path = Path(tmp_dir) / "state.json"
        Path(tmp_dir, "problem.md").write_text(SOURCE_TEXT, encoding="utf-8")
        self.ok(run_cli("init", "--goal", "Who did it?", "-o", str(state_path)))
        self.ok(self.record(state_path, STORY_PATCH | ({} if answer is None else {"answer": answer})))
        return state_path

    def record(self, state_path: Path, patch: dict) -> subprocess.CompletedProcess[str]:
        patch_path = state_path.with_name("patch.json")
        patch_path.write_text(json.dumps(patch), encoding="utf-8")
        return run_cli("record", str(state_path), "--patch", str(patch_path))

    def load(self, state_path: Path) -> dict:
        return json.loads(state_path.read_text(encoding="utf-8"))

    def edit(self, state_path: Path, change) -> None:
        state = self.load(state_path)
        change(state)
        state_path.write_text(json.dumps(state), encoding="utf-8")

    def status(self, result: subprocess.CompletedProcess[str]) -> str:
        return result.stdout.splitlines()[0]


class AuditStatusTests(AuditCase):
    def test_state_without_an_answer_passes_and_lists_what_an_answer_needs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.ok(self.record(state_path, {"nodes": [{"id": "T1", "type": "test", "text": "Ask the cook"}]}))

            audit = run_cli("audit", str(state_path))

            self.ok(audit)
            self.assertEqual(self.status(audit), "no answer claimed")
            self.assertIn("test(s) without a recorded result observation: T1", audit.stdout)
            self.assertEqual(audit.stderr, "")

    def test_a_goals_only_candidate_is_not_its_answer_until_named(self) -> None:
        # A half-finished graph with one candidate would otherwise count as a claim.
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.ok(self.record(state_path, {"remove_nodes": ["CS2"]}))

            audit = run_cli("audit", str(state_path))

            self.ok(audit)
            self.assertEqual(self.status(audit), "no answer claimed")

    def test_grounded_answer_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS1")

            audit = run_cli("audit", str(state_path))

            self.ok(audit)
            self.assertEqual(self.status(audit), "answer CS1: checks pass")

    def test_failed_answer_checks_are_counted_and_fail_the_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS2")
            self.ok(self.record(state_path, {"nodes": [{"id": "T1", "type": "test", "text": "Ask the cook"}]}))

            audit = run_cli("audit", str(state_path))

            self.fails(audit, "answer candidate CS2 is not evidence-grounded", "test(s) without a recorded result observation: T1")
            self.assertEqual(self.status(audit), "answer CS2: 2 checks fail")

    def test_answer_must_name_exactly_one_candidate(self) -> None:
        cases = {
            "The chauffeur did it.": "summary.answer names no candidate for goal G1",
            "CS1 or CS2": "names several candidates for goal G1: CS1, CS2",
            "CS10": "summary.answer names no candidate for goal G1",
        }
        for answer, expected in cases.items():
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as tmp_dir:
                self.fails(run_cli("audit", str(self.start(tmp_dir, answer=answer))), expected)

    def test_audit_takes_no_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS1")
            draft = Path(tmp_dir) / "answer.md"
            draft.write_text("Final answer: The gardener.", encoding="utf-8")

            rejected = run_cli("audit", str(state_path), "--draft", str(draft))

            # argparse exits with 2 on an argument it does not know.
            self.assertEqual(rejected.returncode, 2, rejected.stdout)
            self.assertIn("unrecognized arguments: --draft", rejected.stderr)

    def test_malformed_graph_and_failed_quote_fail_without_an_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.edit(state_path, lambda state: state["nodes"][1].update({"quote": "The gardener signed in at ten"}))
            quote = run_cli("audit", str(state_path))
            self.fails(quote, "O1", "problem.md")
            self.assertEqual(self.status(quote), "no answer claimed")

            self.edit(state_path, lambda state: state["nodes"].append({"id": "X1", "type": "fact", "text": "Legacy"}))
            self.fails(run_cli("audit", str(state_path)), "invalid type 'fact'")

    def test_audit_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS1")
            for view in (".html", ".index.md"):
                state_path.with_suffix(view).unlink()
            before = state_path.read_text(encoding="utf-8")

            self.ok(run_cli("audit", str(state_path)))

            self.assertEqual(state_path.read_text(encoding="utf-8"), before)
            self.assertEqual(sorted(path.name for path in Path(tmp_dir).iterdir()), ["patch.json", "problem.md", "state.json"])


class ViewShowsTheStatusTests(AuditCase):
    """The reader sees the result `audit` prints, computed when the view is rendered.

    The header already names the answer, so the badge gives only whether it holds."""

    def view_status(self, view: Path) -> str:
        return html.unescape(re.search(r'<p class="status"[^>]*>(.*?)</p>', view.read_text(encoding="utf-8")).group(1))

    def test_live_view_follows_the_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            view = state_path.with_suffix(".html")
            self.assertEqual(self.view_status(view), "no answer claimed")

            self.ok(self.record(state_path, {"answer": "CS1"}))
            self.assertEqual(self.view_status(view), "checks pass")

            self.ok(self.record(state_path, {"nodes": [{"id": "T1", "type": "test", "text": "Ask the cook"}]}))
            self.assertEqual(self.view_status(view), "1 check fails")

    def test_html_command_shows_the_status_audit_prints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS2")
            self.edit(state_path, lambda state: state["nodes"][1].update({"quote": "The gardener signed in at ten"}))
            view = Path(tmp_dir) / "report.html"

            self.ok(run_cli("html", str(state_path), "--offline", "-o", str(view)))

            audit = run_cli("audit", str(state_path))
            self.assertEqual(self.status(audit), "answer CS2: 2 checks fail")
            self.assertEqual(self.status(audit), f"answer CS2: {self.view_status(view)}")


class AnswerIsSetByThePatchTests(AuditCase):
    def test_patch_sets_and_clears_the_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)

            self.ok(self.record(state_path, {"answer": " CS1 "}))
            self.assertEqual(self.load(state_path)["summary"]["answer"], "CS1")
            self.assertIn("Answer: CS1", state_path.with_suffix(".index.md").read_text(encoding="utf-8"))

            self.ok(self.record(state_path, {"answer": ""}))
            self.assertEqual(self.load(state_path)["summary"]["answer"], "")

    def test_work_continues_after_an_answer(self) -> None:
        # The user rejects the answer: one patch records what they said and withdraws the claim.
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir, answer="CS1")
            self.ok(run_cli("audit", str(state_path)))

            self.ok(self.record(state_path, {
                "nodes": [
                    {"id": "O2", "type": "observation", "text": "The user says the gardener was abroad", "source": "user"},
                    {"id": "T1", "type": "test", "text": "Check who else had the key"},
                ],
                "edges": [edge("O2", "CS1", "contradicts", likelihood_ratio=0.2), edge("O2", "T1", "prompts")],
                "answer": "",
            }))

            audit = run_cli("audit", str(state_path))
            self.ok(audit)
            self.assertEqual(self.status(audit), "no answer claimed")


class RemovedStopCertificateTests(AuditCase):
    def test_stop_validate_and_doctor_are_gone(self) -> None:
        for command in ("stop", "validate", "doctor"):
            with self.subTest(command=command):
                result = run_cli(command, "state.json")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("invalid choice", result.stderr)

    def test_init_takes_no_profile(self) -> None:
        for option in (("--strict",), ("--profile", "strict")):
            with self.subTest(option=option[0]):
                result = run_cli("init", "--goal", "Who did it?", *option)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn(option[0], result.stderr)

        state = json.loads(run_cli("init", "--goal", "Who did it?").stdout)
        self.assertEqual(sorted(state), ["edges", "nodes", "summary"])

    def test_state_carrying_stop_policy_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)
            self.edit(state_path, lambda state: state.update({"stop_policy": {"severity": "error"}}))

            for rejected in (run_cli("audit", str(state_path)), run_cli("refresh", str(state_path)), self.record(state_path, {"answer": "CS1"})):
                self.fails(rejected, "stop_policy was removed")

    def test_state_carrying_a_copy_of_the_graph_is_rejected(self) -> None:
        copies = {
            "report": {"answer": "CS1", "candidates": [{"id": "CS1", "why": "The boots."}]},
            "presentation": {"highlight_nodes": ["CS1"]},
            "view": {"winning_path": ["O1", "CS1"]},
        }
        for section, content in copies.items():
            with self.subTest(section=section), tempfile.TemporaryDirectory() as tmp_dir:
                state_path = self.start(tmp_dir)
                self.edit(state_path, lambda state: state.update({section: content}))

                for rejected in (run_cli("audit", str(state_path)), run_cli("refresh", str(state_path)), self.record(state_path, {"answer": "CS1"})):
                    self.fails(rejected, f"{section} was removed")

    def test_patch_takes_no_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = self.start(tmp_dir)

            self.fails(self.record(state_path, {"answer": "CS1", "outcome": "solved"}), "outcome")


if __name__ == "__main__":
    unittest.main()
