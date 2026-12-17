"""A correlation group is a list of edge ids plus one combined joint_probability or likelihood_ratio."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
sys.path.insert(0, str(PACKAGE_ROOT / "src"))

from reasoning_graph.costs import node_effective_truth_costs, probability_from_cost, resolve_edge_groups
from reasoning_graph.schema_validation import patch_schema_errors, state_schema_errors
from reasoning_graph.validation import validate_state


def edge(source, target, relation, **extra):
    return {"from": source, "to": target, "type": relation, **extra}


def grouped_state(relation="supports", **group):
    """Two observations bear on H1 through the same relation; F1 groups their edges."""
    default_weight = (
        {"joint_probability": 0.7}
        if relation == "premise_of"
        else {"likelihood_ratio": 2.0 if relation == "supports" else 0.5}
    )
    factor = {"id": "F1", "edges": ["O1-H1", "O2-H1"], **default_weight, **group}
    return {
        "nodes": [
            {"id": "O1", "type": "observation", "text": "First log line"},
            {"id": "O2", "type": "observation", "text": "Second log line of the same request"},
            {"id": "O3", "type": "observation", "text": "Unrelated reading"},
            {"id": "H1", "type": "hypothesis", "text": "Target"},
            {"id": "H2", "type": "hypothesis", "text": "Other target"},
        ],
        "edges": [edge("O1", "H1", relation), edge("O2", "H1", relation)],
        "factors": [factor],
    }


def belief(state, node_id="H1"):
    return probability_from_cost(node_effective_truth_costs(state)[node_id])


def errors_of(state):
    return validate_state(state).errors


@pytest.mark.parametrize("relation,weight,expected", [
    ("supports", {"likelihood_ratio": 2}, 2 / 3),       # One ratio 2, not two: odds 1 -> 2.
    ("supports", {"likelihood_ratio": 5}, 5 / 6),
    ("contradicts", {"likelihood_ratio": 0.5}, 1 / 3),  # Ratio 0.5, once.
    ("contradicts", {"likelihood_ratio": 0.25}, 1 / 5),
    ("premise_of", {"joint_probability": 0.85}, 0.85),  # Joint probability, not 0.95 * 0.95.
    ("premise_of", {"joint_probability": 0.3}, 0.3),
])
def test_group_counts_its_edges_once_at_the_combined_weight(relation, weight, expected):
    state = grouped_state(relation, **weight)
    assert validate_state(state).ok, errors_of(state)
    assert belief(state) == pytest.approx(expected)

    del state["factors"]
    independent = {"supports": 0.8, "contradicts": 0.2, "premise_of": 0.95 * 0.95}[relation]
    assert belief(state) == pytest.approx(independent)


def test_ungrouped_edge_still_counts_beside_a_group():
    state = grouped_state("supports")
    state["edges"].append(edge("O3", "H1", "supports", likelihood_ratio=3))
    assert validate_state(state).ok, errors_of(state)
    # Group ratio 2 and independent ratio 3 give odds 6.
    assert belief(state) == pytest.approx(6 / 7)


def test_group_takes_an_optional_note():
    state = grouped_state(note="Both lines come from one failed request.")
    assert not state_schema_errors(state)
    assert not patch_schema_errors({"factors": state["factors"]})
    assert validate_state(state).ok, errors_of(state)


def invalid_groups():
    def too_few(state):
        state["factors"][0]["edges"] = ["O1-H1"]

    def repeated_edge(state):
        state["factors"][0]["edges"] = ["O1-H1", "O1-H1"]

    def missing_edge(state):
        state["factors"][0]["edges"] = ["O1-H1", "O9-H1"]

    def mixed_relations(state):
        state["edges"][1]["type"] = "contradicts"

    def different_targets(state):
        state["edges"][1] = edge("O2", "H2", "supports")
        state["factors"][0]["edges"] = ["O1-H1", "O2-H2"]

    def ungroupable_relation(state):
        for item in state["edges"]:
            item["type"] = "prompts"

    def edge_in_two_groups(state):
        state["edges"].append(edge("O3", "H1", "supports"))
        state["factors"].append({"id": "F2", "edges": ["O2-H1", "O3-H1"], "likelihood_ratio": 1.5})

    def grouped_edge_with_its_own_lr(state):
        state["edges"][0]["likelihood_ratio"] = 3

    def missing_weight(state):
        del state["factors"][0]["likelihood_ratio"]

    def supports_group_with_wrong_direction_lr(state):
        state["factors"][0]["likelihood_ratio"] = 0.5

    def supports_group_with_lr_one(state):
        state["factors"][0]["likelihood_ratio"] = 1

    def supports_group_with_joint_probability(state):
        del state["factors"][0]["likelihood_ratio"]
        state["factors"][0]["joint_probability"] = 0.8

    def supports_group_with_both_weights(state):
        state["factors"][0]["joint_probability"] = 0.8

    def contradicts_group_with_wrong_direction_lr(state):
        for item in state["edges"]:
            item["type"] = "contradicts"
        state["factors"][0]["likelihood_ratio"] = 2

    def premise_group_with_lr(state):
        for item in state["edges"]:
            item["type"] = "premise_of"
        state["factors"][0]["likelihood_ratio"] = 2

    def premise_group_with_invalid_joint_prob(state):
        for item in state["edges"]:
            item["type"] = "premise_of"
        del state["factors"][0]["likelihood_ratio"]
        state["factors"][0]["joint_probability"] = 1.0

    def premise_group_with_bool_joint_prob(state):
        for item in state["edges"]:
            item["type"] = "premise_of"
        del state["factors"][0]["likelihood_ratio"]
        state["factors"][0]["joint_probability"] = True

    def group_with_nonfinite_lr(state):
        state["factors"][0]["likelihood_ratio"] = float("inf")

    return {
        "too few edges": (too_few, "at least two"),
        "repeated edge": (repeated_edge, "at least two"),
        "missing edge": (missing_edge, "references missing edge 'O9-H1'"),
        "mixed relations": (mixed_relations, "must share one type"),
        "different targets": (different_targets, "must share one target"),
        "ungroupable relation": (ungroupable_relation, "premise_of, supports, or contradicts"),
        "edge in two groups": (edge_in_two_groups, "edge O2-H1 is already grouped by F1"),
        "grouped edge with its own likelihood_ratio": (grouped_edge_with_its_own_lr, "edge O1-H1 is grouped by F1 and must not carry its own likelihood_ratio"),
        "missing weight": (missing_weight, "factors[0].likelihood_ratio is required for a supports group"),
        "supports group with lr < 1": (supports_group_with_wrong_direction_lr, "factors[0].likelihood_ratio for supports must be > 1"),
        "supports group with lr == 1": (supports_group_with_lr_one, "factors[0].likelihood_ratio for supports must be > 1"),
        "supports group with joint_probability": (supports_group_with_joint_probability, "factors[0]: supports group takes likelihood_ratio, not joint_probability"),
        "supports group with both weights": (supports_group_with_both_weights, "factors[0]: supports group takes likelihood_ratio, not joint_probability"),
        "contradicts group with lr > 1": (contradicts_group_with_wrong_direction_lr, "factors[0].likelihood_ratio for contradicts must be in (0, 1)"),
        "premise_of group with likelihood_ratio": (premise_group_with_lr, "factors[0].joint_probability is required for a premise_of group"),
        "premise_of group with joint_probability == 1": (premise_group_with_invalid_joint_prob, "factors[0].joint_probability must be in (0, 1)"),
        "premise_of group with bool joint_probability": (premise_group_with_bool_joint_prob, "joint_probability: True is not of type 'number'"),
        "group with nonfinite likelihood_ratio": (group_with_nonfinite_lr, "factors[0].likelihood_ratio must be finite"),
    }


@pytest.mark.parametrize("label", sorted(invalid_groups()))
def test_invalid_group_is_rejected(label):
    edit, expected = invalid_groups()[label]
    state = grouped_state()
    edit(state)
    errors = errors_of(state)
    assert any(expected in error for error in errors), errors


def test_resolve_edge_groups_rejects_bool_joint_probability_directly():
    state = grouped_state("premise_of", joint_probability=True)
    groups, errors = resolve_edge_groups(state)
    assert groups == []
    assert any("factors[0].joint_probability must be a finite number" in error for error in errors), errors


@pytest.mark.parametrize("field,value,replacement", [
    ("score", 3, "likelihood_ratio"),
    ("relation", "supports", "edges"),
    ("target", "H1", "edges"),
    ("inputs", ["O1", "O2"], "edges"),
    ("aggregation", {"kind": "likelihood", "if_target_true": 0.6, "if_target_false": 0.2}, "likelihood_ratio"),
    ("reason", "One request.", "note"),
    ("effective_truth_cost", 0.5, "computed"),
])
def test_removed_group_fields_are_rejected_and_name_the_replacement(field, value, replacement):
    state = grouped_state()
    state["factors"][0][field] = value
    assert state_schema_errors(state)
    assert patch_schema_errors({"factors": state["factors"]})
    errors = errors_of(state)
    assert any(f"{field} was removed" in error and replacement in error for error in errors), errors
