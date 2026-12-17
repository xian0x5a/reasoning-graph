"""Record rejects prior, ratio, factor-weight, and anchoring violations without touching state."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
sys.path.insert(0, str(PACKAGE_ROOT / "src"))

from reasoning_graph.cli import starter_state
from reasoning_graph.costs import node_effective_truth_costs, probability_from_cost


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "from reasoning_graph.cli import main; raise SystemExit(main())", *args],
        capture_output=True,
        text=True,
        cwd=PACKAGE_ROOT,
        timeout=20,
    )


def valid_patch() -> dict:
    return {
        "nodes": [
            {"id": "A2", "type": "hypothesis", "text": "Second branch", "prior": 0.5},
            {"id": "D1", "type": "hypothesis", "text": "Conclusion"},
            {"id": "E2", "type": "observation", "text": "Reading", "prior": 0.9},
        ],
        "edges": [
            {"from": "A2", "to": "D1", "type": "premise_of"},
            {"from": "E2", "to": "D1", "type": "premise_of"},
        ],
    }


def patch_for(invalid_part: str) -> dict:
    patch = valid_patch()
    if invalid_part.startswith("removed_") and invalid_part not in ("removed_edge_reasoning", "removed_edge_score", "removed_edge_likelihood", "removed_factor_score"):
        patch["nodes"][0][invalid_part.removeprefix("removed_")] = 0.9 if invalid_part != "removed_score" else 3
    elif invalid_part.startswith("update_"):
        field = invalid_part.removeprefix("update_")
        patch["update_nodes"] = [{"id": "E0", "set": {field: 3 if field == "score" else 0.9}}]
    elif invalid_part == "removed_edge_score":
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports", "score": 3})
    elif invalid_part == "removed_edge_likelihood":
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports", "likelihood": {"if_target_true": 0.8, "if_target_false": 0.2}})
    elif invalid_part == "removed_factor_score":
        patch["factors"] = [{"id": "F1", "edges": ["A2-D1", "E2-D1"], "score": 4}]
    elif invalid_part == "prior_at_one":
        patch["nodes"][0]["prior"] = 1.0
    elif invalid_part == "prior_at_zero":
        patch["nodes"][0]["prior"] = 0
    elif invalid_part == "prior_bool":
        patch["nodes"][0]["prior"] = True
    elif invalid_part == "lr_on_a_premise_edge":
        patch["edges"][0]["likelihood_ratio"] = 2
    elif invalid_part == "lr_supports_at_one":
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports", "likelihood_ratio": 1})
    elif invalid_part == "lr_contradicts_above_one":
        patch["edges"].append({"from": "E2", "to": "A2", "type": "contradicts", "likelihood_ratio": 2})
    elif invalid_part == "prior_on_a_goal":
        patch["update_nodes"] = [{"id": "G1", "set": {"prior": 0.5}}]
    elif invalid_part == "factor_supports_missing_weight":
        patch["edges"].append({"from": "E0", "to": "A2", "type": "supports"})
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports"})
        patch["factors"] = [{"id": "F1", "edges": ["E0-A2", "E2-A2"]}]
    elif invalid_part == "factor_premise_missing_weight":
        patch["factors"] = [{"id": "F1", "edges": ["A2-D1", "E2-D1"]}]
    elif invalid_part == "factor_supports_both_weights":
        patch["edges"].append({"from": "E0", "to": "A2", "type": "supports"})
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports"})
        patch["factors"] = [{"id": "F1", "edges": ["E0-A2", "E2-A2"], "likelihood_ratio": 3, "joint_probability": 0.8}]
    elif invalid_part == "factor_supports_lr_one":
        patch["edges"].append({"from": "E0", "to": "A2", "type": "supports"})
        patch["edges"].append({"from": "E2", "to": "A2", "type": "supports"})
        patch["factors"] = [{"id": "F1", "edges": ["E0-A2", "E2-A2"], "likelihood_ratio": 1}]
    else:  # removed_edge_reasoning
        patch["edges"][0]["reasoning"] = "The conclusion rests on this premise."
    return patch


INVALID_PARTS = {
    "removed_score": "score was removed; use prior",
    "removed_probability": "probability was removed; use prior",
    "removed_confidence": "confidence was removed; use prior",
    "removed_posterior": "posterior was removed; use prior",
    "removed_edge_score": "score was removed; use likelihood_ratio",
    "removed_edge_likelihood": "likelihood was removed; use likelihood_ratio",
    "removed_factor_score": "score was removed",
    "update_score": "score was removed; use prior",
    "update_posterior": "posterior was removed; use prior",
    "prior_at_one": "prior must be in (0, 1)",
    "prior_at_zero": "prior must be in (0, 1)",
    "prior_bool": "prior must be a finite number",
    "lr_on_a_premise_edge": "likelihood_ratio is only valid on supports/contradicts edges",
    "lr_supports_at_one": "likelihood_ratio for supports must be > 1",
    "lr_contradicts_above_one": "likelihood_ratio for contradicts must be in (0, 1)",
    "prior_on_a_goal": "prior is only valid on observation and hypothesis nodes",
    "factor_supports_missing_weight": "factors[0].likelihood_ratio is required for a supports group",
    "factor_premise_missing_weight": "factors[0].joint_probability is required for a premise_of group",
    "factor_supports_both_weights": "factors[0]: supports group takes likelihood_ratio, not joint_probability",
    "factor_supports_lr_one": "factors[0].likelihood_ratio for supports must be > 1",
    "removed_edge_reasoning": "reasoning was removed; use the optional note",
}


@pytest.mark.parametrize("invalid_part", sorted(INVALID_PARTS))
def test_invalid_patch_does_not_modify_state(tmp_path, invalid_part):
    state = starter_state("default")
    state["nodes"].append({"id": "E0", "type": "observation", "text": "Existing observation", "prior": 0.8})
    state_path = tmp_path / "state.json"
    patch_path = tmp_path / "patch.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")

    original = state_path.read_bytes()

    patch_path.write_text(json.dumps(patch_for(invalid_part)), encoding="utf-8")
    result = run("record", str(state_path), "--patch", str(patch_path))
    assert result.returncode != 0
    assert INVALID_PARTS[invalid_part] in result.stderr
    if invalid_part.startswith("factor_"):
        assert "is not valid under any of the given schemas" not in result.stderr
    assert state_path.read_bytes() == original


@pytest.mark.parametrize("state,expected_error", [
    (
        {"nodes": [{"id": "H1", "type": "hypothesis", "text": "Claim", "prior": 1}], "edges": []},
        "prior must be in (0, 1)",
    ),
    (
        {"nodes": [{"id": "H1", "type": "hypothesis", "text": "Claim", "prior": 0}], "edges": []},
        "prior must be in (0, 1)",
    ),
    (
        {
            "nodes": [
                {"id": "O1", "type": "observation", "text": "Signal"},
                {"id": "H1", "type": "hypothesis", "text": "Claim"},
            ],
            "edges": [{"from": "O1", "to": "H1", "type": "supports", "likelihood_ratio": 1}],
        },
        "likelihood_ratio for supports must be > 1",
    ),
], ids=["prior-1", "prior-0", "supports-lr-1"])
def test_mermaid_cli_rejects_boundary_priors_and_ratios(tmp_path, state, expected_error):
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    result = run("mermaid", str(state_path))
    assert result.returncode != 0
    assert expected_error in result.stderr


def test_inherited_candidate_applies_atomically(tmp_path):
    state = starter_state("default")
    state["nodes"].append({"id": "A2", "type": "hypothesis", "text": "Existing premise", "prior": 0.5})
    state_path = tmp_path / "state.json"
    patch_path = tmp_path / "patch.json"
    state_path.write_text(json.dumps(state), encoding="utf-8")


    patch = valid_patch()
    # Grounding must use the merged graph, not just the nodes in this patch.
    patch["nodes"] = [node for node in patch["nodes"] if node["id"] != "A2"]
    patch["nodes"].append({"id": "CS1", "type": "hypothesis", "text": "The answer is 42"})
    patch["edges"].extend([
        {"from": "D1", "to": "CS1", "type": "premise_of"},
        {"from": "CS1", "to": "G1", "type": "answers", "answer_kind": "exact_answer"},
    ])
    patch["edges"][0]["note"] = "Dr. A. Smith checked U.S. and U.K. records, e.g. Fig. 2."
    patch_path.write_text(json.dumps(patch), encoding="utf-8")
    result = run("record", str(state_path), "--patch", str(patch_path))
    assert result.returncode == 0, result.stderr
    updated = json.loads(state_path.read_text(encoding="utf-8"))
    assert probability_from_cost(node_effective_truth_costs(updated)["CS1"]) == pytest.approx(0.45)
    # Persisting a patch stores what was authored, nothing computed.
    assert updated["nodes"] == state["nodes"] + patch["nodes"]
