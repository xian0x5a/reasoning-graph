"""Truth cost, belief, and evidence-update helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .models import BELIEF_NODE_TYPES, FACTOR_RELATIONS
from .state import by_id, edge_id
from .utils import require_non_negative_float


# Direct probabilities and Bayesian likelihood ratios with defaults, so an author writes a
# number only where the default is wrong (ADR 0020). Only mathematical and semantic invariants
# are enforced: prior in (0, 1), supports > 1, contradicts in (0, 1).
DEFAULT_CLAIM_PRIOR = {"observation": 0.95, "hypothesis": 0.5}
DEFAULT_EVIDENCE_RATIO = {"supports": 2.0, "contradicts": 0.5}
EVIDENCE_EDGE_TYPES = ("supports", "contradicts")
# Observation contradictions at ÷5 (likelihood_ratio <= 0.2) or stronger are marked on the
# node label and detail card so a strong conflict stays visible beside stacked support.
STRONG_CONTRADICTION_RATIO = 0.2
# A ruled-out claim is a status, not a weight: any finite ratio loses to enough stacked
# support, which left user-rejected answers rendering at 95%. The cap applies after all
# evidence, to the claim and to every claim resting on it through `premise_of`, grouped or
# not, so neither stacked support nor a premise group lifts it back.
RULED_OUT_EDGE_TYPE = "rules_out"
RULED_OUT_BELIEF = 0.001


class RemovedInputError(ValueError):
    """An input the state format no longer takes; validation names its replacement."""


# One name meant a premise of a claim and a test's result, which carries no belief (ADR 0017).
REMOVED_EDGE_TYPES = {
    "leads_to": "leads_to was split; use premise_of for a premise of a claim, or yields from a test to the observation of its result",
}
# The type split one claim in two: an answer label beside the claim it reasons about (ADR 0019).
REMOVED_NODE_TYPES = {
    "candidate_solution": "candidate_solution was removed; a candidate is a hypothesis with an answers edge to its goal; "
    "move answer_kind onto that edge",
}

# Fields replaced by direct `prior` on claims and `likelihood_ratio` on evidence edges (ADR 0020).
# `posterior` let an author overrule the graph's own evidence; belief always follows the recorded inputs.
REMOVED_NODE_PRIOR_FIELDS = ("score", "confidence", "probability", "posterior")
REMOVED_EDGE_WEIGHT_FIELDS = ("score", "likelihood")
# A group names its edges, which already carry the relation, the target, and the sources.
REMOVED_GROUP_FIELDS = {
    "score": "use joint_probability for premise_of groups, or likelihood_ratio for supports/contradicts groups",
    "relation": "list the grouped edge ids in edges",
    "target": "list the grouped edge ids in edges",
    "inputs": "list the grouped edge ids in edges",
    "aggregation": "use joint_probability for premise_of groups, or likelihood_ratio for supports/contradicts groups",
    "reason": "use note",
    "effective_truth_cost": "belief is computed when the graph is rendered",
}


def _require_finite_number(value: Any, field: str) -> float:
    # bool is an int subclass; True/False must not pass as numeric values, and strings are not JSON numbers.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number, got {value!r}")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(f"{field} must be representable as a finite number") from None
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite, got {value!r}")
    return number


def removed_node_prior_message(owner: str, field: str) -> str:
    return f"{owner}: {field} was removed; use prior, a probability in (0, 1), or omit it to take the default"


def removed_edge_weight_message(owner: str, field: str) -> str:
    return (
        f"{owner}: {field} was removed; use likelihood_ratio (> 1 for supports, in (0, 1) for contradicts), "
        "or omit it to take the default"
    )


def require_probability(value: Any, field: str = "prior") -> float:
    """Validate a probability strictly in (0, 1): 0 and 1 yield infinite log-odds."""
    probability = _require_finite_number(value, field)
    if not 0 < probability < 1:
        raise ValueError(f"{field} must be in (0, 1), got {probability!r}")
    return probability


def require_likelihood_ratio(value: Any, relation: str, field: str = "likelihood_ratio") -> float:
    """Validate a Bayesian likelihood ratio matching its edge direction."""
    ratio = _require_finite_number(value, field)
    if relation == "supports":
        if not ratio > 1:
            raise ValueError(f"{field} for supports must be > 1, got {ratio!r}")
        return ratio
    if relation == "contradicts":
        if not 0 < ratio < 1:
            raise ValueError(f"{field} for contradicts must be in (0, 1), got {ratio!r}")
        return ratio
    raise ValueError(f"{field} is only valid on supports/contradicts, got {relation!r}")


def probability_cost(value: Any, field: str = "probability") -> float:
    return -math.log(require_probability(value, field))


def likelihood_ratio_from_edge(edge: dict[str, Any]) -> float:
    """Likelihood ratio of an evidence edge: its authored value, or the default."""
    for field in REMOVED_EDGE_WEIGHT_FIELDS:
        if field in edge:
            raise RemovedInputError(removed_edge_weight_message(f"edge {edge_id(edge)}", field))
    relation = str(edge.get("type"))
    if "likelihood_ratio" not in edge:
        return DEFAULT_EVIDENCE_RATIO[relation]
    return require_likelihood_ratio(edge["likelihood_ratio"], relation)


@dataclass(frozen=True)
class EdgeGroup:
    """Edges into one target that count once, at one combined probability or likelihood ratio."""

    group_id: str
    relation: str
    target: str
    edge_ids: tuple[str, ...]
    sources: tuple[str, ...]
    # joint_probability for premise_of groups; likelihood_ratio for supports/contradicts groups.
    weight: float


def removed_factor_field_errors(factors: list[Any]) -> list[str]:
    """Reject removed factor fields with messages naming their replacements."""
    errors: list[str] = []
    for index, factor in enumerate(factors):
        if not isinstance(factor, dict):
            continue
        label = f"factors[{index}]"
        errors.extend(
            f"{label}: {field} was removed; {replacement}"
            for field, replacement in REMOVED_GROUP_FIELDS.items()
            if field in factor
        )
    return errors


def resolve_edge_groups(state: dict[str, Any]) -> tuple[list[EdgeGroup], list[str]]:
    """Resolve each `factors` record against the edges it names; return the valid groups and every error."""

    factors = state.get("factors") or []
    if not isinstance(factors, list):
        return [], ["factors must be a list when present"]
    edges = {edge_id(edge): edge for edge in state.get("edges", []) if isinstance(edge, dict)}
    groups: list[EdgeGroup] = []
    errors: list[str] = []
    grouped_by: dict[str, str] = {}
    for index, factor in enumerate(factors):
        label = f"factors[{index}]"
        if not isinstance(factor, dict):
            errors.append(f"{label} must be object")
            continue
        name = factor["id"] if isinstance(factor.get("id"), str) and factor.get("id") else label
        found = [f"{label}: {field} was removed; {replacement}" for field, replacement in REMOVED_GROUP_FIELDS.items() if field in factor]

        edge_ids = factor.get("edges")
        if (
            not isinstance(edge_ids, list)
            or not all(isinstance(eid, str) and eid for eid in edge_ids)
            or len(set(edge_ids)) < 2
            or len(set(edge_ids)) != len(edge_ids)
        ):
            found.append(f"{label}.edges must list at least two different edge ids")
            edge_ids = []
        found.extend(f"{label}.edges references missing edge {eid!r}" for eid in edge_ids if eid not in edges)
        members = [edges[eid] for eid in edge_ids if eid in edges]
        relations = sorted({str(member.get("type")) for member in members})
        targets = sorted({str(member.get("to")) for member in members})
        if len(relations) > 1:
            found.append(f"{label}.edges must share one type, got {', '.join(relations)}")
        elif relations and relations[0] not in FACTOR_RELATIONS:
            found.append(f"{label}.edges must be premise_of, supports, or contradicts edges, got {relations[0]}")
        if len(targets) > 1:
            found.append(f"{label}.edges must share one target, got {', '.join(targets)}")
        for member in members:
            member_id = edge_id(member)
            if member_id in grouped_by:
                found.append(f"{label}: edge {member_id} is already grouped by {grouped_by[member_id]}")
            grouped_by.setdefault(member_id, name)
            if "likelihood_ratio" in member:
                found.append(
                    f"{label}: edge {member_id} is grouped by {name} and must not carry its own likelihood_ratio; "
                    "the group's likelihood_ratio is the one number"
                )

        weight: float | None = None
        relation = relations[0] if len(relations) == 1 and relations[0] in FACTOR_RELATIONS else None
        if relation == "premise_of":
            if "likelihood_ratio" in factor:
                found.append(f"{label}: premise_of group takes joint_probability, not likelihood_ratio")
            if "joint_probability" not in factor:
                found.append(f"{label}.joint_probability is required for a premise_of group, a probability in (0, 1)")
            else:
                try:
                    weight = require_probability(factor["joint_probability"], f"{label}.joint_probability")
                except ValueError as exc:
                    found.append(str(exc))
        elif relation in EVIDENCE_EDGE_TYPES:
            if "joint_probability" in factor:
                found.append(f"{label}: {relation} group takes likelihood_ratio, not joint_probability")
            if "likelihood_ratio" not in factor:
                found.append(f"{label}.likelihood_ratio is required for a {relation} group")
            else:
                try:
                    weight = require_likelihood_ratio(factor["likelihood_ratio"], relation, f"{label}.likelihood_ratio")
                except ValueError as exc:
                    found.append(str(exc))
        else:
            has_jp = "joint_probability" in factor
            has_lr = "likelihood_ratio" in factor
            if has_jp and has_lr:
                found.append(f"{label} must set only one of joint_probability or likelihood_ratio")
            elif not has_jp and not has_lr and "score" not in factor:
                found.append(
                    f"{label} requires joint_probability (for premise_of groups) or likelihood_ratio (for supports/contradicts groups)"
                )
            if has_jp:
                try:
                    require_probability(factor["joint_probability"], f"{label}.joint_probability")
                except ValueError as exc:
                    found.append(str(exc))
            if has_lr:
                try:
                    ratio = _require_finite_number(factor["likelihood_ratio"], f"{label}.likelihood_ratio")
                    if ratio <= 0 or ratio == 1:
                        found.append(f"{label}.likelihood_ratio must be > 0 and not 1, got {ratio!r}")
                except ValueError as exc:
                    found.append(str(exc))

        errors.extend(found)
        if not found and relation is not None and weight is not None:
            groups.append(
                EdgeGroup(
                    group_id=name,
                    relation=relation,
                    target=targets[0],
                    edge_ids=tuple(edge_ids),
                    sources=tuple(str(member.get("from")) for member in members),
                    weight=weight,
                )
            )
    return groups, errors


def probability_from_log_odds(log_odds: float) -> float:
    if log_odds >= 0:
        if log_odds > 745:
            return 1.0
        denominator = 1.0 + math.exp(-log_odds)
        return 1.0 / denominator
    if log_odds < -745:
        return 0.0
    odds = math.exp(log_odds)
    return odds / (1.0 + odds)


def log_odds_from_probability(probability: float) -> float:
    if probability >= 1.0:
        return math.inf
    if probability <= 0.0:
        return -math.inf
    return math.log(probability / (1.0 - probability))


def probability_from_cost(cost: float) -> float:
    if cost <= 0:
        return 1.0
    if cost > 745:
        return 0.0
    return math.exp(-cost)


def truth_cost_from_log_odds(log_odds: float) -> float:
    """Compute finite truth cost without underflowing tiny probabilities to zero."""

    try:
        log_odds = float(log_odds)
    except (TypeError, ValueError):
        raise ValueError(f"log odds must be numeric, got {log_odds!r}")
    if math.isnan(log_odds) or log_odds == -math.inf:
        raise ValueError(f"log odds must be finite or positive certainty, got {log_odds}")
    if log_odds == math.inf:
        return 0.0
    if log_odds >= 0:
        return math.log1p(math.exp(-log_odds))
    return -log_odds + math.log1p(math.exp(log_odds))


def format_belief(probability: float) -> str:
    """A belief as a whole percent, for a reader comparing claims at a glance.

    The ends are clamped, not rounded: a belief never reaches certainty, so 100% and 0% would mislead.
    """
    percent = round(probability * 100)
    if percent >= 100:
        return ">99%"
    if percent <= 0:
        return "<1%"
    return f"{percent}%"


def format_factor(factor: float) -> str:
    """Format an odds multiplier or divisor (> 1) cleanly for readers."""
    if factor >= 1e6:
        return f"{factor:.3g}"
    if factor >= 1000:
        return f"{round(factor)}"
    formatted = f"{factor:.3g}"
    if formatted == "1" and factor > 1:
        # Avoid printing ×1 or ÷1 for a ratio like 1.001 that strictly moves odds.
        formatted = f"{factor:.6g}"
        if formatted == "1":
            return "1+"
    return formatted


def format_number(value: float) -> str:
    """Compact authored number for the index file."""
    return f"{float(value):g}"


def node_belief_label(node: dict[str, Any], effective_truth_cost: float) -> str:
    """Label a claim's effective belief; objectives/actions have no truth score."""
    if node.get("type") not in BELIEF_NODE_TYPES:
        return ""
    return f"belief {format_belief(probability_from_cost(effective_truth_cost))}"


@dataclass(frozen=True)
class Challenge:
    """The strongest recorded case against a claim, for a reader: `ruled out by O7`, or
    `÷5 by O6` (or stronger, e.g. `÷10 by O6`) for strong contradictions from observations."""

    lead: str
    sources: tuple[str, ...]

    def text(self) -> str:
        return f"{self.lead} {', '.join(self.sources)}"


def strongest_challenges(state: dict[str, Any]) -> dict[str, Challenge]:
    """Per claim, its strongest challenge, if any.

    A strong contradiction (÷5 or stronger) can sit beside a high belief when enough support
    outweighs it; the mark keeps that conflict in view apart from the number. Only observation
    sources count: a claim source divides by less than its ratio says, scaled by its own belief.
    """
    nodes = {node.get("id"): node for node in state.get("nodes", []) if isinstance(node, dict)}

    def all_observed(sources: tuple[str, ...]) -> bool:
        return all(nodes.get(source, {}).get("type") == "observation" for source in sources)

    ruled_out_by: dict[str, list[str]] = {}
    strong_contradictions: dict[str, list[tuple[float, tuple[str, ...]]]] = {}
    groups, _ = resolve_edge_groups(state)
    grouped_edge_ids = {eid for group in groups for eid in group.edge_ids}
    for edge in state.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source, target, relation = str(edge.get("from")), str(edge.get("to")), edge.get("type")
        if relation == RULED_OUT_EDGE_TYPE:
            ruled_out_by.setdefault(target, []).append(source)
        elif relation == "contradicts" and edge_id(edge) not in grouped_edge_ids and all_observed((source,)):
            raw_ratio = edge.get("likelihood_ratio", DEFAULT_EVIDENCE_RATIO["contradicts"])
            if isinstance(raw_ratio, bool) or not isinstance(raw_ratio, (int, float)):
                continue
            ratio = float(raw_ratio)
            if not math.isfinite(ratio) or not 0 < ratio < 1:
                continue
            if ratio <= STRONG_CONTRADICTION_RATIO + 1e-12:
                strong_contradictions.setdefault(target, []).append((ratio, (source,)))
    for group in groups:
        if group.relation == "contradicts" and all_observed(group.sources) and group.weight <= STRONG_CONTRADICTION_RATIO + 1e-12:
            strong_contradictions.setdefault(group.target, []).append((group.weight, group.sources))

    challenges: dict[str, Challenge] = {}
    for target, entries in strong_contradictions.items():
        min_ratio = min(ratio for ratio, _ in entries)
        strongest_sources = tuple(
            source
            for ratio, sources in entries
            if math.isclose(ratio, min_ratio, rel_tol=1e-9, abs_tol=0.0)
            for source in sources
        )
        challenges[target] = Challenge(f"÷{format_factor(1.0 / min_ratio)} by", strongest_sources)
    for target, sources in ruled_out_by.items():
        challenges[target] = Challenge("ruled out by", tuple(sources))
    return challenges


def node_prior(node: dict[str, Any] | None, premise_backed: bool = False) -> float | None:
    """Probability a claim's own prior sets, or its type default when nothing else gives it a belief.

    None when no prior applies. A premise-backed claim has none: it is deduced from its premises
    and takes no prior (`truth_inputs` rejects one), and a default on every deduced claim would
    halve belief at each step of a chain. Goals, constraints, and tests have none either.
    """

    if not node:
        return None
    # Direct cost consumers do not necessarily run validation first; reject removed
    # inputs rather than silently computing without them.
    for field in REMOVED_NODE_PRIOR_FIELDS:
        if field in node:
            raise RemovedInputError(removed_node_prior_message(f"node {node.get('id')}", field))
    if node.get("type") not in BELIEF_NODE_TYPES or premise_backed:
        return None
    if "prior" in node:
        return require_probability(node["prior"], "prior")
    return DEFAULT_CLAIM_PRIOR[str(node["type"])]


def node_local_truth_cost(node: dict[str, Any] | None, premise_backed: bool = False) -> float:
    """Cost of a claim's prior; nothing when no prior applies."""
    prior = node_prior(node, premise_backed)
    return 0.0 if prior is None else probability_cost(prior)


def node_priors(state: dict[str, Any]) -> dict[str, float | None]:
    """Each node's prior, as the belief computation applies it."""
    inputs = truth_inputs(state)
    return {node_id: node_prior(node, node_id in inputs.premise_backed_nodes) for node_id, node in inputs.nodes.items()}


def edge_weight_label(relation: str, weight: float | None) -> str:
    """How far an edge or group moves its target, for a reader.

    Evidence multiplies or divides the odds (`×2`, `÷5`), the default included. A premise
    group counts as one joint probability. An ungrouped premise has no weight of its own.
    """
    if relation in EVIDENCE_EDGE_TYPES:
        ratio = DEFAULT_EVIDENCE_RATIO[relation] if weight is None else require_likelihood_ratio(weight, relation)
        if relation == "contradicts":
            return f"÷{format_factor(1.0 / ratio)}"
        return f"×{format_factor(ratio)}"
    if weight is None:
        return ""
    return f"joint {format_belief(require_probability(weight, 'joint_probability'))}"


def assert_acyclic_premise_dependencies(premise_sources: dict[str, list[str]]) -> None:
    """Reject dependency cycles before any factor cost replacement."""

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        if node_id in visiting:
            raise ValueError(f"cycle in truth dependency graph at {node_id}")
        visiting.add(node_id)
        for source_id in premise_sources.get(node_id, []):
            visit(source_id)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in premise_sources:
        visit(node_id)


@dataclass(frozen=True)
class EvidenceUpdate:
    """One odds-space update on a claim: an ungrouped edge or a group of edges."""

    log_likelihood_ratio: float
    source_ids: tuple[str, ...]


class PriorOnDeductionError(ValueError):
    """A claim deduced from its premises (`premise_of` edges) carries a prior of its own."""


def prior_on_deduction_message(node_ids: list[str]) -> str:
    return (
        f"prior on {', '.join(node_ids)}: a claim with premise_of edges into it takes its belief from those premises and carries no prior; unset it. "
        "If the premises would not make it certain, add what is missing as a premise of its own, a hypothesis; "
        "if it would survive losing one of them, link that one by supports instead"
    )


@dataclass(frozen=True)
class TruthInputs:
    """Validated graph inputs to belief propagation, shared by cost and grounding checks."""

    nodes: dict[str, dict[str, Any]]
    premise_sources: dict[str, list[str]]
    ungrouped_premise_sources: dict[str, list[str]]
    premise_group_costs: dict[str, list[float]]
    # Per-node updates after grouping, in edge-then-group order.
    evidence_updates: dict[str, list[EvidenceUpdate]]
    # Claims whose belief comes from a claim premise or a premise group.
    premise_backed_nodes: set[str]
    # Claims an observation rules out, and claims resting on one through `premise_of`;
    # their belief is capped at RULED_OUT_BELIEF and they are never evidence-grounded.
    ruled_out_nodes: set[str]


def truth_inputs(state: dict[str, Any]) -> TruthInputs:
    """Collect premises and evidence updates, validating edges and groups."""

    nodes = by_id(state.get("nodes", []), "node")
    # `mermaid` renders without validating; a leftover candidate_solution must fail, not
    # render as a claim with no prior.
    for node_id, node in nodes.items():
        if node.get("type") in REMOVED_NODE_TYPES:
            raise RemovedInputError(f"node {node_id}: {REMOVED_NODE_TYPES[node['type']]}")
    groups, group_errors = resolve_edge_groups(state)
    if group_errors:
        raise ValueError(group_errors[0])
    grouped_edge_ids = {eid for group in groups for eid in group.edge_ids}

    premise_sources: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    ungrouped_premise_sources: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    # Evidence from a non-observation source is scaled by that source's belief,
    # so it is a truth dependency just like a premise.
    truth_dependencies: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    evidence_updates: dict[str, list[EvidenceUpdate]] = {}
    ruled_out_nodes: set[str] = set()

    for edge in state.get("edges", []):
        if not isinstance(edge, dict):
            continue
        edge_type = edge.get("type")
        # `mermaid` renders without validating; a leftover leads_to must fail, not drop out
        # of the belief walk and leave its target at the default.
        if edge_type in REMOVED_EDGE_TYPES:
            raise RemovedInputError(f"edge {edge_id(edge)}: {REMOVED_EDGE_TYPES[edge_type]}")
        # Validate every evidence edge, including those the belief walk never reaches.
        if edge_type in EVIDENCE_EDGE_TYPES:
            likelihood_ratio = likelihood_ratio_from_edge(edge)
        src = edge.get("from")
        dst = edge.get("to")
        if not isinstance(src, str) or not isinstance(dst, str) or src not in nodes or dst not in nodes:
            continue
        grouped = edge_id(edge) in grouped_edge_ids
        if edge_type == "premise_of":
            premise_sources[dst].append(src)
            truth_dependencies[dst].append(src)
            if not grouped:
                ungrouped_premise_sources[dst].append(src)
        elif edge_type in EVIDENCE_EDGE_TYPES:
            if nodes[src].get("type") != "observation":
                truth_dependencies[dst].append(src)
            if not grouped:
                evidence_updates.setdefault(dst, []).append(EvidenceUpdate(math.log(likelihood_ratio), (src,)))
        elif edge_type == RULED_OUT_EDGE_TYPE:
            ruled_out_nodes.add(dst)
    assert_acyclic_premise_dependencies(truth_dependencies)

    # A group is an explicit bundle of dependent edges; its weight replaces theirs.
    premise_group_costs: dict[str, list[float]] = {node_id: [] for node_id in nodes}
    for group in groups:
        if group.target not in nodes or any(source not in nodes for source in group.sources):
            continue
        if group.relation == "premise_of":
            premise_group_costs[group.target].append(probability_cost(group.weight, "joint_probability"))
        else:
            evidence_updates.setdefault(group.target, []).append(EvidenceUpdate(math.log(group.weight), group.sources))

    premise_backed_nodes = {
        node_id
        for node_id in nodes
        if premise_group_costs[node_id] or premise_sources[node_id]
    }
    # A prior meant the claim's starting probability while open and a doubt about the step once
    # premises arrived, so a lemma at 0.3 fell to 27% when proved (ADR 0016).
    prior_on_deductions = sorted(node_id for node_id in premise_backed_nodes if "prior" in nodes[node_id])
    if prior_on_deductions:
        raise PriorOnDeductionError(prior_on_deduction_message(prior_on_deductions))

    return TruthInputs(
        nodes=nodes,
        premise_sources=premise_sources,
        ungrouped_premise_sources=ungrouped_premise_sources,
        premise_group_costs=premise_group_costs,
        evidence_updates=evidence_updates,
        premise_backed_nodes=premise_backed_nodes,
        ruled_out_nodes=_resting_on(ruled_out_nodes, premise_sources),
    )


def _resting_on(roots: set[str], premise_sources: dict[str, list[str]]) -> set[str]:
    """The roots and every claim that rests on one of them through a chain of premises."""
    closed = set(roots)
    changed = bool(closed)
    while changed:
        added = {node_id for node_id, premises in premise_sources.items() if node_id not in closed and closed.intersection(premises)}
        closed |= added
        changed = bool(added)
    return closed


def evidence_grounded_node_ids(inputs: TruthInputs) -> set[str]:
    """Claims whose belief is earned from observations rather than hand-set priors.

    Observations are the base. A claim is grounded when every one of its
    premises (`premise_of` edges) is grounded, or when its evidence favors it (net
    likelihood ratio > 1) counting supporting updates only from grounded sources
    and contradicting updates from any source: unbacked support cannot lift a
    claim, but unbacked doubt still weighs. A prior never grounds a
    claim. Evidence cycles between claims are rejected by `truth_inputs`.
    """

    grounded = {node_id for node_id, node in inputs.nodes.items() if node.get("type") == "observation"}

    def is_grounded_by(node_id: str) -> bool:
        # A ruled-out claim fails the answer check, as a strong enough contradiction does.
        if node_id in inputs.ruled_out_nodes:
            return False
        premises = inputs.premise_sources.get(node_id, [])
        if premises and all(premise in grounded for premise in premises):
            return True
        net_log_likelihood_ratio = sum(
            update.log_likelihood_ratio
            for update in inputs.evidence_updates.get(node_id, [])
            if update.log_likelihood_ratio < 0 or all(source in grounded for source in update.source_ids)
        )
        return net_log_likelihood_ratio > 0

    changed = True
    while changed:
        newly_grounded = {node_id for node_id in inputs.nodes if node_id not in grounded and is_grounded_by(node_id)}
        grounded |= newly_grounded
        changed = bool(newly_grounded)
    return grounded


def node_effective_truth_costs(state: dict[str, Any]) -> dict[str, float]:
    """Compute effective node truth costs from premises and likelihood updates.

    Incoming `premise_of` edges are required premises and contribute source truth
    cost to the target's base belief. A `premise_of` group replaces its members'
    costs with its `joint_probability`.
    Incoming `supports`/`contradicts` edges update that base belief in odds
    space; a group replaces its members' updates with its `likelihood_ratio`.
    Computed beliefs are returned as costs; authored inputs are never rewritten.
    """

    inputs = truth_inputs(state)
    evidence_grounded = evidence_grounded_node_ids(inputs)
    memo: dict[str, float] = {}
    visiting: set[str] = set()

    def effective_log_likelihood_ratio(update: EvidenceUpdate) -> float:
        # Observation ratios already include source reliability. A claim is only as
        # strong as its belief b = exp(-c): ratio r acts as (1 - b) + b * r, treating
        # a false source as uninformative. Unbacked support is ignored; doubt always weighs.
        claim_sources = [source for source in update.source_ids if inputs.nodes[source].get("type") != "observation"]
        if not claim_sources:
            return update.log_likelihood_ratio
        if update.log_likelihood_ratio > 0 and not all(source in evidence_grounded for source in update.source_ids):
            return 0.0
        # Group sources are treated as jointly true with independent beliefs.
        # Compute log((1 - b) + b * r) = log(-expm1(-c) + exp(log_r - c)) in log space
        # so extreme ratios and c == 0 never overflow expm1 or hit log1p(-1).
        source_cost = sum(effective_cost(source) for source in claim_sources)
        if source_cost <= 0.0:
            return update.log_likelihood_ratio
        log_false = math.log(-math.expm1(-source_cost))
        log_true_r = update.log_likelihood_ratio - source_cost
        high = max(log_false, log_true_r)
        return high + math.log1p(math.exp(-abs(log_false - log_true_r)))

    def effective_cost(node_id: str) -> float:
        if node_id in memo:
            return memo[node_id]
        if node_id in visiting:
            raise ValueError(f"cycle in truth dependency graph at {node_id}")
        node = inputs.nodes.get(node_id)
        if not node:
            return 0.0

        visiting.add(node_id)
        local_cost = node_local_truth_cost(node, node_id in inputs.premise_backed_nodes)
        ungrouped_source_cost = sum(effective_cost(source_id) for source_id in inputs.ungrouped_premise_sources.get(node_id, []))
        premise_cost = sum(inputs.premise_group_costs.get(node_id, [])) + ungrouped_source_cost
        base_cost = local_cost + premise_cost
        updates = inputs.evidence_updates.get(node_id, [])
        if updates:
            # Stay in log space: exp(-base_cost) can underflow for valid inherited
            # beliefs. expm1 also preserves precision near explicit certainty.
            log_odds = -base_cost - math.log(-math.expm1(-base_cost)) if base_cost > 0 else math.inf
            for update in updates:
                log_odds += effective_log_likelihood_ratio(update)
            cost = truth_cost_from_log_odds(log_odds)
        else:
            cost = base_cost
        if node_id in inputs.ruled_out_nodes:
            cost = max(cost, probability_cost(RULED_OUT_BELIEF))
        cost = require_non_negative_float(cost, f"node {node_id} truth cost")
        visiting.remove(node_id)
        memo[node_id] = cost
        return cost

    for node_id in inputs.nodes:
        effective_cost(node_id)
    return memo
