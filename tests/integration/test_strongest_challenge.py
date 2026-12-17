"""The page marks the strongest challenge to a claim: an observation contradiction at <= 0.2 (÷5 or stronger) or a rule-out."""

import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
sys.path.insert(0, str(PACKAGE_ROOT / "src"))

from reasoning_graph.costs import strongest_challenges
from reasoning_graph.mermaid import to_mermaid
from reasoning_graph.page import html_document
from reasoning_graph.validation import validate_state

RENDER_MODES = ("mermaid", "offline")


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "--project", str(REPO_ROOT), "run", "reasoning-graph", *args],
        cwd=REPO_ROOT, text=True, capture_output=True,
    )


def edge(source: str, target: str, edge_type: str, **extra) -> dict:
    return {"from": source, "to": target, "type": edge_type, **extra}


def state_with(*edges: dict, factors: list | None = None) -> dict:
    state = {
        "summary": {"answer": "CS1"},
        "nodes": [
            {"id": "G1", "type": "goal", "text": "Who did it?"},
            *({"id": f"O{i}", "type": "observation", "text": f"Observation {i}", "source": "case.txt"} for i in (1, 2, 3)),
            {"id": "H1", "type": "hypothesis", "text": "A hypothesis"},
            {"id": "CS1", "type": "hypothesis", "text": "The answer"},
        ],
        "edges": [edge("H1", "CS1", "premise_of"), edge("CS1", "G1", "answers", answer_kind="exact_answer"), *edges],
    }
    if factors:
        state["factors"] = factors
    assert validate_state(state).ok
    return state


def claim_contradiction_state() -> dict:
    """H2, a claim, contradicts H1 at likelihood_ratio 0.05."""
    state = state_with()
    state["nodes"].append({"id": "H2", "type": "hypothesis", "text": "A rival hypothesis"})
    state["edges"].append(edge("H2", "H1", "contradicts", likelihood_ratio=0.05))
    assert validate_state(state).ok
    return state


def card(document: str, node_id: str) -> str:
    """The card's visible text: tags dropped, entities decoded."""
    markup = re.search(rf'<article class="detail-card[^"]*"[^>]* id="details-{node_id}".*?</article>', document, re.DOTALL)[0]
    return html.unescape(re.sub(r"<[^>]+>", "", markup))


def node_label(mermaid: str, node_id: str) -> str:
    return re.search(rf'^\s+{node_id}\["(.*?)"\]', mermaid, re.MULTILINE)[1]


@pytest.mark.parametrize("render_mode", RENDER_MODES)
@pytest.mark.parametrize("lr,divisor", [(0.2, "÷5"), (0.1, "÷10"), (0.05, "÷20")])
def test_an_ungrouped_strong_observation_contradiction_marks_the_claim(render_mode: str, lr: float, divisor: str) -> None:
    state = state_with(edge("O1", "H1", "contradicts", likelihood_ratio=lr))
    mermaid = to_mermaid(state)
    document = html_document(state, mermaid, render_mode=render_mode)

    assert f"{divisor} by O1" in node_label(mermaid, "H1")
    assert f"{divisor} by O1" in document
    assert f"Strongest against: {divisor} by O1" in card(document, "H1")
    assert f"{divisor} by" not in node_label(mermaid, "CS1")


def test_a_strong_contradiction_factors_group_marks_the_claim_with_the_groups_sources() -> None:
    state = state_with(
        edge("O1", "H1", "contradicts"), edge("O2", "H1", "contradicts"),
        factors=[{"id": "F1", "edges": ["O1-H1", "O2-H1"], "likelihood_ratio": 0.1}],
    )
    mermaid = to_mermaid(state)
    marked = re.search(r"÷10 by ([^\"]*)", node_label(mermaid, "H1"))

    assert marked and "O1" in marked[1] and "O2" in marked[1]
    assert re.search(r"Strongest against: ÷10 by [^<]*O1[^<]*O2|Strongest against: ÷10 by [^<]*O2[^<]*O1",
                     card(html_document(state, mermaid), "H1"))


def test_multiple_strong_contradictions_show_strongest_divisor_and_group_ties() -> None:
    # O2 at 0.1 (÷10) beats O1 at 0.2 (÷5)
    stronger = state_with(
        edge("O1", "H1", "contradicts", likelihood_ratio=0.2),
        edge("O2", "H1", "contradicts", likelihood_ratio=0.1),
    )
    mermaid = to_mermaid(stronger)
    assert "÷10 by O2" in node_label(mermaid, "H1")
    assert "O1" not in node_label(mermaid, "H1")
    assert "Strongest against: ÷10 by O2" in card(html_document(stronger, mermaid), "H1")

    # Ties at 0.1 (÷10) group both sources together
    tied = state_with(
        edge("O1", "H1", "contradicts", likelihood_ratio=0.1),
        edge("O2", "H1", "contradicts", likelihood_ratio=0.1),
    )
    tied_mermaid = to_mermaid(tied)
    marked = re.search(r"÷10 by ([^\"]*)", node_label(tied_mermaid, "H1"))
    assert marked and "O1" in marked[1] and "O2" in marked[1]


@pytest.mark.parametrize("render_mode", RENDER_MODES)
@pytest.mark.parametrize("contradiction", [
    edge("O1", "H1", "contradicts", likelihood_ratio=0.25),
    edge("O1", "H1", "contradicts", likelihood_ratio=0.2001),
    # A claim source divides by less than its ratio says, scaled by its own belief.
    edge("CS1", "H1", "contradicts", likelihood_ratio=0.05),
], ids=["weaker-than-div5", "just-above-0.2", "claim-source"])
def test_a_contradiction_weaker_than_div5_or_from_a_claim_gives_no_mark(render_mode: str, contradiction: dict) -> None:
    state = state_with(contradiction) if contradiction["from"] != "CS1" else claim_contradiction_state()
    mermaid = to_mermaid(state)
    document = html_document(state, mermaid, render_mode=render_mode)

    assert "÷5 by" not in mermaid + document
    assert "÷20 by" not in mermaid + document
    assert "Strongest against" not in document


def test_strongest_challenges_rejects_overflowing_integer_ratio_with_value_error() -> None:
    state = {
        "nodes": [
            {"id": "O1", "type": "observation", "text": "Observation"},
            {"id": "H1", "type": "hypothesis", "text": "Claim"},
        ],
        "edges": [edge("O1", "H1", "contradicts", likelihood_ratio=10**400)],
    }
    with pytest.raises(ValueError, match="finite number"):
        strongest_challenges(state)


@pytest.mark.parametrize("render_mode", RENDER_MODES)
def test_a_ruled_out_claim_shows_the_rule_out_instead_of_the_contradiction(render_mode: str) -> None:
    state = state_with(edge("O1", "H1", "contradicts", likelihood_ratio=0.1), edge("O2", "H1", "rules_out"))
    mermaid = to_mermaid(state)
    document = html_document(state, mermaid, render_mode=render_mode)

    assert "ruled out by O2" in node_label(mermaid, "H1")
    assert "ruled out by O2" in document
    assert "÷10 by" not in node_label(mermaid, "H1")
    assert "÷10 by" not in card(document, "H1")


def test_the_mark_never_reaches_record_or_audit_output() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        state_path = Path(tmp_dir, "state.json")
        state_path.write_text(json.dumps(state_with(edge("O1", "H1", "contradicts", likelihood_ratio=0.1), edge("O2", "CS1", "rules_out"))), encoding="utf-8")

        for command in (("audit", str(state_path)), ("refresh", str(state_path))):
            result = run_cli(*command)
            shown = result.stdout + result.stderr
            assert "÷10" not in shown and "ruled out by" not in shown and "Strongest against" not in shown
        assert "÷10" not in state_path.with_suffix(".index.md").read_text(encoding="utf-8")
