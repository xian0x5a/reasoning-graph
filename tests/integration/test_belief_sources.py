"""Defaults and premises give every claim its starting belief; priors and likelihood ratios are written directly."""

import math
import sys
from copy import deepcopy
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "skills" / "reasoning-graph" / "cli"
sys.path.insert(0, str(PACKAGE_ROOT / "src"))

from reasoning_graph.costs import node_effective_truth_costs, probability_from_cost
from reasoning_graph.policy import ranked_candidates
from reasoning_graph.validation import validate_state


CLAIM_DEFAULTS = {"observation": 0.95, "hypothesis": 0.5}


def edge(source, target, relation="premise_of", **extra):
    return {"from": source, "to": target, "type": relation,
            **extra}


def claim_state(node_type="hypothesis", **extra):
    """N1 is a candidate when it is a hypothesis: only a hypothesis may answer a goal."""
    return {
        "nodes": [
            {"id": "G1", "type": "goal", "text": "Find the answer"},
            {"id": "N1", "type": node_type, "text": "The answer is 42", **extra},
        ],
        "edges": [edge("N1", "G1", "answers", answer_kind="exact_answer")] if node_type == "hypothesis" else [],
    }


def belief(state, node_id="N1"):
    return probability_from_cost(node_effective_truth_costs(state)[node_id])


@pytest.mark.parametrize("node_type,expected", sorted(CLAIM_DEFAULTS.items()))
def test_claim_without_prior_takes_its_type_default(node_type, expected):
    state = claim_state(node_type)
    result = validate_state(state)
    assert result.ok, result.errors
    assert belief(state) == pytest.approx(expected)
    assert belief(state, "G1") == 1.0  # Objectives have no truth penalty.


@pytest.mark.parametrize("prior", [0.001, 0.1, 0.5, 0.95, 0.999])
@pytest.mark.parametrize("node_type", sorted(CLAIM_DEFAULTS))
def test_claim_prior_sets_belief_directly(node_type, prior):
    state = claim_state(node_type, prior=prior)
    assert validate_state(state).ok
    assert belief(state) == pytest.approx(prior)


# Observations are recorded as seen, so only a hypothesis takes premises.
@pytest.mark.parametrize("node_type", sorted(set(CLAIM_DEFAULTS) - {"observation"}))
def test_premise_backed_claim_adds_no_default_factor(node_type):
    # A default of 0.5 on every derived claim would halve belief at each step of a chain.
    state = claim_state(node_type)
    state["nodes"].extend([
        {"id": "A1", "type": "hypothesis", "text": "Premise", "prior": 0.7},
        {"id": "D1", "type": "hypothesis", "text": "Intermediate conclusion"},
    ])
    state["edges"].extend([edge("A1", "D1"), edge("D1", "N1")])
    result = validate_state(state)
    assert result.ok, result.errors
    assert belief(state) == pytest.approx(0.7)


@pytest.mark.parametrize("relation,expected", [("supports", 2 / 3), ("contradicts", 1 / 3)])
def test_evidence_edge_without_ratio_takes_the_default(relation, expected):
    state = claim_state()
    state["nodes"].append({"id": "E1", "type": "observation", "text": "Observation"})
    state["edges"].append(edge("E1", "N1", relation))
    assert validate_state(state).ok
    assert belief(state) == pytest.approx(expected)


@pytest.mark.parametrize("relation,lr,expected", [
    ("supports", 1.2, 1.2 / 2.2),
    ("supports", 5.0, 5 / 6),
    ("supports", 20.0, 20 / 21),
    ("contradicts", 0.5, 1 / 3),
    ("contradicts", 0.2, 1 / 6),
    ("contradicts", 0.05, 0.05 / 1.05),
])
def test_evidence_likelihood_ratio_updates_odds_directly(relation, lr, expected):
    state = claim_state()
    state["nodes"].append({"id": "E1", "type": "observation", "text": "Observation"})
    state["edges"].append(edge("E1", "N1", relation, likelihood_ratio=lr))
    assert validate_state(state).ok
    assert belief(state) == pytest.approx(expected)


def test_premise_group_replaces_the_default():
    state = claim_state()
    state["nodes"].extend([
        {"id": "S1", "type": "observation", "text": "First reading"},
        {"id": "S2", "type": "observation", "text": "Second reading of the same log"},
    ])
    state["edges"].extend([edge("S1", "N1"), edge("S2", "N1")])
    state["factors"] = [{"id": "F1", "edges": ["S1-N1", "S2-N1"], "joint_probability": 0.85}]
    result = validate_state(state)
    assert result.ok, result.errors
    assert belief(state) == pytest.approx(0.85)


def test_candidate_ranking_uses_inherited_belief():
    state = claim_state()
    state["nodes"].extend([
        {"id": "O1", "type": "observation", "text": "Observed clue"},
        {"id": "CS2", "type": "hypothesis", "text": "The answer is 43", "prior": 0.7},
    ])
    state["edges"].extend([edge("O1", "N1"), edge("CS2", "G1", "answers", answer_kind="exact_answer")])
    assert validate_state(state).ok
    ranked = ranked_candidates(state)
    assert [(item["id"], item["belief"]) for item in ranked] == [("N1", 0.95), ("CS2", 0.7)]


def test_computed_belief_recalculates_without_writing_node_priors():
    state = claim_state()
    state["nodes"].extend([
        {"id": "E1", "type": "observation", "text": "Premise", "prior": 0.7},
        {"id": "L1", "type": "observation", "text": "Independent observation"},
        {"id": "D1", "type": "hypothesis", "text": "Inference"},
    ])
    state["edges"].extend([edge("E1", "D1"), edge("L1", "D1", "supports"), edge("D1", "N1")])
    original = deepcopy(state)
    assert validate_state(state).ok
    # Inherited 0.7; ratio 2 gives odds 14/3.
    assert belief(state) == pytest.approx(14 / 17)
    assert ranked_candidates(state)[0]["belief"] == pytest.approx(14 / 17, abs=1e-6)
    assert state == original

    state["nodes"][2]["prior"] = 0.5
    updated = deepcopy(state)
    # Inherited 0.5; ratio 2 gives odds 2.
    assert belief(state) == pytest.approx(2 / 3)
    assert state == updated


def test_long_chain_keeps_a_finite_cost_after_an_evidence_update():
    # 400 premises at 0.1 put the base belief far below what a float holds.
    state = claim_state("hypothesis")
    premises = [{"id": f"P{index}", "type": "hypothesis", "text": "Unlikely premise", "prior": 0.1} for index in range(400)]
    state["nodes"].extend([*premises, {"id": "E1", "type": "observation", "text": "Signal"}])
    state["edges"].extend([*(edge(premise["id"], "N1") for premise in premises), edge("E1", "N1", "supports", likelihood_ratio=2)])

    assert validate_state(state).ok
    cost = node_effective_truth_costs(state)["N1"]
    assert cost == pytest.approx(400 * -math.log(0.1) - math.log(2))


def test_extreme_priors_and_ratios_stay_numerically_finite():
    state = {
        "nodes": [
            {"id": "O1", "type": "observation", "text": "Strong observation", "prior": 0.999999},
            {"id": "O2", "type": "observation", "text": "Second strong observation", "prior": 0.999999},
            {"id": "O3", "type": "observation", "text": "Rare observation", "prior": 1e-12},
            {"id": "H_SAT", "type": "hypothesis", "text": "Saturated source", "prior": 0.999999},
            {"id": "H_LOW", "type": "hypothesis", "text": "Rare claim", "prior": 1e-12},
            {"id": "H_TARGET_CONTRA", "type": "hypothesis", "text": "Contradicted by saturated claim"},
            {"id": "H_TARGET_SUPP", "type": "hypothesis", "text": "Supported by saturated claim"},
        ],
        "edges": [
            # Two huge supports saturate H_SAT's truth cost to 0.0 (log_odds > 745).
            edge("O1", "H_SAT", "supports", likelihood_ratio=1e200),
            edge("O2", "H_SAT", "supports", likelihood_ratio=1e200),
            edge("O3", "H_LOW", "contradicts", likelihood_ratio=1e-20),
            edge("H_SAT", "H_TARGET_CONTRA", "contradicts", likelihood_ratio=1e-300),
            edge("H_SAT", "H_TARGET_SUPP", "supports", likelihood_ratio=1e300),
        ],
    }
    assert validate_state(state).ok
    costs = node_effective_truth_costs(state)
    for node_id, cost in costs.items():
        assert math.isfinite(cost), f"{node_id} cost is not finite: {cost}"
        assert cost >= 0.0
        prob = probability_from_cost(cost)
        assert math.isfinite(prob) and 0.0 <= prob <= 1.0
    # H_SAT is saturated (source_cost == 0), so its 1e-300 contradiction and 1e300 support act at full strength.
    assert costs["H_SAT"] == 0.0
    assert costs["H_TARGET_CONTRA"] == pytest.approx(300 * math.log(10))
    assert costs["H_TARGET_SUPP"] == pytest.approx(0.0, abs=1e-12)
    assert costs["H_LOW"] == pytest.approx(32 * math.log(10))


def test_near_certain_and_high_prior_claim_sources_scale_extreme_ratios_accurately():
    state = {
        "nodes": [
            {"id": "O1", "type": "observation", "text": "Overwhelming evidence"},
            # One 1e300 support from prior 0.5 leaves source_cost = log1p(1e-300) > 0, just short of saturation.
            {"id": "H_NEAR_CERT", "type": "hypothesis", "text": "Near-certain claim"},
            {"id": "H_HIGH_PRIOR", "type": "hypothesis", "text": "High-prior claim", "prior": 0.999999},
            {"id": "H_FROM_NEAR_CONTRA", "type": "hypothesis", "text": "Contradicted by near-certain claim"},
            {"id": "H_FROM_NEAR_SUPP", "type": "hypothesis", "text": "Supported by near-certain claim"},
            {"id": "H_FROM_HIGH_CONTRA", "type": "hypothesis", "text": "Contradicted by high-prior claim"},
        ],
        "edges": [
            edge("O1", "H_NEAR_CERT", "supports", likelihood_ratio=1e300),
            edge("H_NEAR_CERT", "H_FROM_NEAR_CONTRA", "contradicts", likelihood_ratio=1e-300),
            edge("H_NEAR_CERT", "H_FROM_NEAR_SUPP", "supports", likelihood_ratio=1e300),
            edge("H_HIGH_PRIOR", "H_FROM_HIGH_CONTRA", "contradicts", likelihood_ratio=1e-300),
        ],
    }
    assert validate_state(state).ok
    costs = node_effective_truth_costs(state)
    # H_NEAR_CERT has 1 - b ≈ 1e-300, so (1 - b) + b * 1e-300 ≈ 2e-300 -> cost ≈ 300 * ln(10) - ln(2).
    assert costs["H_NEAR_CERT"] > 0.0
    assert costs["H_FROM_NEAR_CONTRA"] == pytest.approx(300 * math.log(10) - math.log(2))
    assert costs["H_FROM_NEAR_SUPP"] == pytest.approx(0.0, abs=1e-12)
    # H_HIGH_PRIOR has 1 - b = 1e-6, capping the 1e-300 contradiction at effective ratio ~1e-6 -> cost ≈ 6 * ln(10).
    assert costs["H_FROM_HIGH_CONTRA"] == pytest.approx(6 * math.log(10), rel=1e-5)


def hypothesis_evidence_state(source_nodes, source_edges, relation, likelihood_ratio):
    """N1 starts at 0.5; H2 bears evidence on it with the given relation and likelihood_ratio."""
    state = claim_state()
    state["nodes"].extend(source_nodes)
    state["edges"].extend([*source_edges, edge("H2", "N1", relation, likelihood_ratio=likelihood_ratio)])
    return state


def test_support_from_an_ungrounded_hypothesis_has_no_effect_on_belief():
    state = hypothesis_evidence_state([{"id": "H2", "type": "hypothesis", "text": "Guess", "prior": 0.95}], [], "supports", 5)
    assert belief(state) == pytest.approx(0.5)


def test_support_from_a_grounded_hypothesis_is_scaled_by_its_belief():
    # H2 has belief 0.5 from O1, so ratio 5 becomes 1 + 0.5 * 4 = 3: odds 1 -> 3.
    state = hypothesis_evidence_state(
        [{"id": "O1", "type": "observation", "text": "Clue", "prior": 0.5}, {"id": "H2", "type": "hypothesis", "text": "Lemma"}],
        [edge("O1", "H2")],
        "supports",
        5,
    )
    assert belief(state) == pytest.approx(0.75)


def test_contradiction_from_an_ungrounded_hypothesis_is_scaled_by_its_belief():
    # Ratio 0.2 at source belief 0.5 becomes (1 - 0.5) + 0.5 * 0.2 = 0.6: odds 1 -> 0.6.
    state = hypothesis_evidence_state([{"id": "H2", "type": "hypothesis", "text": "Rival"}], [], "contradicts", 0.2)
    assert belief(state) == pytest.approx(0.375)


def test_claim_sourced_group_scales_by_product_of_source_beliefs():
    state = claim_state()
    state["nodes"].extend([
        {"id": "O1", "type": "observation", "text": "Clue", "prior": 0.5},
        {"id": "O2", "type": "observation", "text": "Clue 2", "prior": 0.8},
        {"id": "H2", "type": "hypothesis", "text": "Lemma 1"},
        {"id": "H3", "type": "hypothesis", "text": "Lemma 2"},
    ])
    state["edges"].extend([
        edge("O1", "H2"),
        edge("O2", "H3"),
        edge("H2", "N1", "supports"),
        edge("H3", "N1", "supports"),
    ])
    state["factors"] = [{"id": "F1", "edges": ["H2-N1", "H3-N1"], "likelihood_ratio": 6}]
    assert validate_state(state).ok
    # b = 0.5 * 0.8 = 0.4; scaled ratio = (1 - 0.4) + 0.4 * 6 = 3.0; odds 1 -> 3 => belief 0.75
    assert belief(state) == pytest.approx(0.75)


def test_observation_evidence_is_not_scaled_by_its_prior():
    state = claim_state()
    state["nodes"].append({"id": "O1", "type": "observation", "text": "Clue", "prior": 0.5})
    state["edges"].append(edge("O1", "N1", "supports", likelihood_ratio=5))
    assert belief(state) == pytest.approx(5 / 6)


def test_ungrounded_support_does_not_raise_a_grounded_candidate():
    state = claim_state()
    state["nodes"].extend([
        {"id": "O1", "type": "observation", "text": "Clue", "prior": 0.7},
        {"id": "H2", "type": "hypothesis", "text": "Guess", "prior": 0.95},
    ])
    state["edges"].extend([edge("O1", "N1"), edge("H2", "N1", "supports", likelihood_ratio=5)])
    assert belief(state) == pytest.approx(0.7)


def test_evidence_cycle_between_hypotheses_is_invalid():
    state = claim_state()
    state["nodes"].extend([
        {"id": "H1", "type": "hypothesis", "text": "First"},
        {"id": "H2", "type": "hypothesis", "text": "Second"},
    ])
    state["edges"].extend([
        edge("H1", "H2", "supports"),
        edge("H2", "H1", "supports"),
        edge("H1", "N1"),
    ])
    result = validate_state(state)
    assert not result.ok
    assert any("cycle" in error for error in result.errors), result.errors
