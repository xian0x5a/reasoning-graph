"""Direct `prior` probabilities on claims and `likelihood_ratio` on evidence edges."""

import json
import math
import sys
import unittest
from pathlib import Path

import jsonschema
import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
sys.path.insert(0, str(PACKAGE_ROOT / "src"))

from reasoning_graph.cli import starter_state
from reasoning_graph.costs import node_effective_truth_costs, probability_from_cost
from reasoning_graph.models import EDGE_TYPES, NODE_TYPES
from reasoning_graph.offline_render import offline_graph_svg
from reasoning_graph.graph_view import compact_node_label
from reasoning_graph.mermaid import to_mermaid
from reasoning_graph.schema_validation import patch_schema_errors, standalone_schema, state_schema_errors
from reasoning_graph.validation import validate_state


REMOVED_NODE_FIELDS = ("score", "confidence", "probability", "posterior")
REMOVED_EDGE_FIELDS = {"score": 3, "likelihood": {"if_target_true": 0.8, "if_target_false": 0.2}}

CLAIM_TYPES = ("hypothesis", "observation")
PRIOR_FREE_TYPES = ("goal", "constraint", "test")
EVIDENCE_EDGE_TYPES = ("contradicts", "supports")
INVALID_PRIORS_JSON = [
    (0, "prior must be in (0, 1)"),
    (0.0, "prior must be in (0, 1)"),
    (1, "prior must be in (0, 1)"),
    (1.0, "prior must be in (0, 1)"),
    (-0.5, "prior must be in (0, 1)"),
    (1.5, "prior must be in (0, 1)"),
    (True, "prior must be a finite number"),
    (False, "prior must be a finite number"),
    ("0.5", "prior must be a finite number"),
    (None, "prior must be a finite number"),
]
INVALID_PRIORS_NONFINITE = [float("nan"), float("inf"), float("-inf")]
INVALID_SUPPORTS_LR_JSON = [
    (0, "likelihood_ratio for supports must be > 1"),
    (-2, "likelihood_ratio for supports must be > 1"),
    (0.5, "likelihood_ratio for supports must be > 1"),
    (1, "likelihood_ratio for supports must be > 1"),
    (1.0, "likelihood_ratio for supports must be > 1"),
    (True, "likelihood_ratio must be a finite number"),
    (False, "likelihood_ratio must be a finite number"),
    ("2", "likelihood_ratio must be a finite number"),
    (None, "likelihood_ratio must be a finite number"),
]
INVALID_CONTRADICTS_LR_JSON = [
    (0, "likelihood_ratio for contradicts must be in (0, 1)"),
    (-0.5, "likelihood_ratio for contradicts must be in (0, 1)"),
    (1, "likelihood_ratio for contradicts must be in (0, 1)"),
    (1.0, "likelihood_ratio for contradicts must be in (0, 1)"),
    (2, "likelihood_ratio for contradicts must be in (0, 1)"),
    (True, "likelihood_ratio must be a finite number"),
    (False, "likelihood_ratio must be a finite number"),
    ("0.5", "likelihood_ratio must be a finite number"),
    (None, "likelihood_ratio must be a finite number"),
]


def build_node(node_type: str, **extra: object) -> dict:
    node: dict = {"id": "N1", "type": node_type, "text": "claim"}
    node.update(extra)
    return node


def state_with(node_type: str, **extra: object) -> dict:
    return {"nodes": [build_node(node_type, **extra)], "edges": []}


def prior_errors(state: dict) -> list[str]:
    return [error for error in validate_state(state).errors if "prior" in error]


def evidence_state(edge_type: str = "supports", **extra: object) -> dict:
    return {
        "nodes": [
            {"id": "O1", "type": "observation", "text": "Signal"},
            {"id": "H1", "type": "hypothesis", "text": "Target"},
        ],
        "edges": [{"from": "O1", "to": "H1", "type": edge_type, **extra}],
    }


@pytest.mark.parametrize("prior", [1e-12, 0.001, 0.5, 0.95, 0.999999])
@pytest.mark.parametrize("node_type", CLAIM_TYPES)
def test_claims_accept_a_prior_in_open_unit_interval(node_type, prior):
    assert not state_schema_errors(state_with(node_type, prior=prior))
    assert not patch_schema_errors({"nodes": [build_node(node_type, prior=prior)]})
    assert not prior_errors(state_with(node_type, prior=prior))


@pytest.mark.parametrize("node_type", CLAIM_TYPES)
def test_claims_need_no_prior(node_type):
    assert not patch_schema_errors({"nodes": [build_node(node_type)]})
    assert not prior_errors(state_with(node_type))


@pytest.mark.parametrize("node_type", PRIOR_FREE_TYPES)
def test_prior_free_types_reject_a_prior(node_type):
    assert state_schema_errors(state_with(node_type, prior=0.5))
    assert any("prior is only valid on" in error for error in prior_errors(state_with(node_type, prior=0.5)))


@pytest.mark.parametrize("value,expected_error", INVALID_PRIORS_JSON)
@pytest.mark.parametrize("node_type", CLAIM_TYPES)
def test_claim_prior_outside_open_unit_interval_is_rejected(node_type, value, expected_error):
    state = state_with(node_type, prior=value)
    assert state_schema_errors(state)
    result = validate_state(state)
    assert any(not error.startswith("schema ") and expected_error in error for error in result.errors), result.errors


@pytest.mark.parametrize("value", INVALID_PRIORS_NONFINITE)
@pytest.mark.parametrize("node_type", CLAIM_TYPES)
def test_nonfinite_claim_prior_is_rejected(node_type, value):
    state = state_with(node_type, prior=value)
    result = validate_state(state)
    assert not result.ok
    assert any(not error.startswith("schema ") and "prior must be finite" in error for error in result.errors), result.errors
    with pytest.raises(ValueError, match="prior must be finite"):
        node_effective_truth_costs(state)


@pytest.mark.parametrize("lr", [1.001, 2, 10, 1e20])
def test_supports_edge_accepts_likelihood_ratio_above_one(lr):
    state = evidence_state("supports", likelihood_ratio=lr)
    assert not state_schema_errors(state)
    assert not patch_schema_errors({"edges": state["edges"]})
    assert validate_state(state).ok


@pytest.mark.parametrize("lr", [1e-20, 0.2, 0.5, 0.999])
def test_contradicts_edge_accepts_likelihood_ratio_in_open_unit_interval(lr):
    state = evidence_state("contradicts", likelihood_ratio=lr)
    assert not state_schema_errors(state)
    assert not patch_schema_errors({"edges": state["edges"]})
    assert validate_state(state).ok


@pytest.mark.parametrize("value,expected_error", INVALID_SUPPORTS_LR_JSON)
def test_invalid_supports_likelihood_ratio_is_rejected(value, expected_error):
    state = evidence_state("supports", likelihood_ratio=value)
    assert state_schema_errors(state)
    result = validate_state(state)
    assert any(not error.startswith("schema ") and expected_error in error for error in result.errors), result.errors


@pytest.mark.parametrize("value,expected_error", INVALID_CONTRADICTS_LR_JSON)
def test_invalid_contradicts_likelihood_ratio_is_rejected(value, expected_error):
    state = evidence_state("contradicts", likelihood_ratio=value)
    assert state_schema_errors(state)
    result = validate_state(state)
    assert any(not error.startswith("schema ") and expected_error in error for error in result.errors), result.errors


@pytest.mark.parametrize("value", INVALID_PRIORS_NONFINITE)
@pytest.mark.parametrize("edge_type", EVIDENCE_EDGE_TYPES)
def test_nonfinite_edge_likelihood_ratio_is_rejected(edge_type, value):
    state = evidence_state(edge_type, likelihood_ratio=value)
    result = validate_state(state)
    assert not result.ok
    assert any(not error.startswith("schema ") and "likelihood_ratio must be finite" in error for error in result.errors), result.errors
    with pytest.raises(ValueError, match="likelihood_ratio must be finite"):
        node_effective_truth_costs(state)


@pytest.mark.parametrize("state,expected_error", [
    (state_with("hypothesis", prior=1), r"prior must be in \(0, 1\)"),
    (state_with("hypothesis", prior=0), r"prior must be in \(0, 1\)"),
    (evidence_state("supports", likelihood_ratio=1), r"likelihood_ratio for supports must be > 1"),
    (evidence_state("contradicts", likelihood_ratio=1), r"likelihood_ratio for contradicts must be in \(0, 1\)"),
], ids=["prior-1", "prior-0", "supports-lr-1", "contradicts-lr-1"])
def test_mermaid_api_rejects_boundary_priors_and_ratios(state, expected_error):
    with pytest.raises(ValueError, match=expected_error):
        to_mermaid(state)


@pytest.mark.parametrize("edge_type", sorted(set(EDGE_TYPES) - set(EVIDENCE_EDGE_TYPES)))
def test_only_evidence_edges_take_a_likelihood_ratio(edge_type):
    state = evidence_state(edge_type, likelihood_ratio=2)
    result = validate_state(state)
    assert any("likelihood_ratio is only valid on supports/contradicts edges" in error for error in result.errors), result.errors


@pytest.mark.parametrize("field", REMOVED_NODE_FIELDS)
@pytest.mark.parametrize("node_type", sorted(NODE_TYPES))
def test_removed_node_fields_are_rejected_and_name_prior(node_type, field):
    node = build_node(node_type, **{field: 3 if field == "score" else 0.9})
    state = {"nodes": [node], "edges": []}
    patch = {"nodes": [node]}
    assert state_schema_errors(state)
    assert patch_schema_errors(patch)
    assert not jsonschema.Draft202012Validator(standalone_schema("state.schema.json")).is_valid(state)
    assert not jsonschema.Draft202012Validator(standalone_schema("patch.schema.json")).is_valid(patch)
    errors = validate_state(state).errors
    assert any(f"{field} was removed" in error and "prior" in error for error in errors), errors


@pytest.mark.parametrize("field,value", sorted(REMOVED_EDGE_FIELDS.items()))
def test_removed_edge_fields_are_rejected_and_name_likelihood_ratio(field, value):
    state = evidence_state(**{field: value})
    assert state_schema_errors(state)
    assert patch_schema_errors({"edges": state["edges"]})
    errors = validate_state(state).errors
    assert any(f"{field} was removed" in error and "likelihood_ratio" in error for error in errors), errors


@pytest.mark.parametrize("field", REMOVED_NODE_FIELDS)
def test_direct_cost_consumers_reject_removed_node_fields(field):
    node = build_node("hypothesis", **{field: 3 if field == "score" else 0.9})
    with pytest.raises(ValueError, match=field):
        node_effective_truth_costs({"nodes": [node], "edges": []})


@pytest.mark.parametrize("field,value", sorted(REMOVED_EDGE_FIELDS.items()))
def test_direct_cost_consumers_reject_removed_edge_fields(field, value):
    state = evidence_state(**{field: value})
    with pytest.raises(ValueError, match=field):
        node_effective_truth_costs(state)


@pytest.mark.parametrize("node_type", sorted(NODE_TYPES))
def test_computed_belief_is_rejected_in_state_and_patch(node_type):
    node = build_node(node_type, belief=0.9)
    assert state_schema_errors({"nodes": [node], "edges": []})
    assert patch_schema_errors({"nodes": [node]})
    errors = validate_state({"nodes": [node], "edges": []}).errors
    assert any("belief was removed from the state" in error for error in errors), errors


def derived_state(**derived: object) -> dict:
    return {
        "nodes": [
            {"id": "E1", "type": "observation", "text": "Observation", "prior": 0.7},
            {"id": "A1", "type": "hypothesis", "text": "Premise", "prior": 0.9},
            {"id": "D1", "type": "hypothesis", "text": "Conclusion", **derived},
        ],
        "edges": [
            {"from": "E1", "to": "D1", "type": "premise_of"},
            {"from": "A1", "to": "D1", "type": "premise_of"},
        ],
    }


def test_derived_belief_is_the_premise_product():
    state = derived_state()
    assert validate_state(state).ok
    assert probability_from_cost(node_effective_truth_costs(state)["D1"]) == pytest.approx(0.63)

    assert "belief 63%" in to_mermaid(state)
    assert "belief 63%" in offline_graph_svg(state)


def test_prior_free_labels_carry_no_belief_line():
    assert compact_node_label(build_node("goal"), 0.0) == "N1\nclaim\ngoal"
    assert compact_node_label(build_node("constraint"), 0.0) == "N1\nclaim\nconstraint"
    assert compact_node_label(build_node("test"), 0.0) == "N1\nclaim\ntest"


@pytest.mark.parametrize("relation,expected", [
    ("supports", 2 / 3),
    ("contradicts", 1 / 3),
])
def test_default_hypothesis_propagates_its_updated_belief(relation, expected):
    fixture = REPO_ROOT / "tests" / "fixtures" / "valid" / "neutral-likelihood-state.json"
    state = json.loads(fixture.read_text(encoding="utf-8"))
    state["edges"][0].update(type=relation)
    assert validate_state(state).ok
    costs = node_effective_truth_costs(state)
    for node_id in ("A1", "D1", "CS1"):
        assert probability_from_cost(costs[node_id]) == pytest.approx(expected)


def test_derived_belief_updates_from_evidence_on_uncertain_premises():
    state = {
        "nodes": [
            {"id": "E1", "type": "observation", "text": "Premise", "prior": 0.7},
            {"id": "E2", "type": "observation", "text": "Counter-observation"},
            {"id": "D1", "type": "hypothesis", "text": "Deterministic conclusion"},
        ],
        "edges": [
            {"from": "E1", "to": "D1", "type": "premise_of"},
            {"from": "E2", "to": "D1", "type": "contradicts", "likelihood_ratio": 0.2},
        ],
    }
    assert validate_state(state).ok
    # Premise 0.7 gives odds 7/3; ratio 0.2 gives odds 7/15 and belief 7/22.
    assert probability_from_cost(node_effective_truth_costs(state)["D1"]) == pytest.approx(7 / 22)


def test_partial_update_can_retain_existing_prior():
    assert not patch_schema_errors({"update_nodes": [{"id": "G1", "set": {"text": "Updated goal"}}]})
    assert validate_state(starter_state("default")).ok


class PriorContractCliTests(unittest.TestCase):
    """Starter objectives need no claim prior."""

    def test_starter_goal_has_no_prior(self) -> None:
        state = starter_state("default")
        self.assertEqual([node["type"] for node in state["nodes"]], ["goal"])
        self.assertNotIn("prior", state["nodes"][0])
