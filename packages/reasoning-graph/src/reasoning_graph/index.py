"""Compact index of a state: what to reread after a context reset instead of the whole JSON.

One line per node, edge, and group, with what is still open first. It holds what was authored,
without source quotes, and nothing computed.
"""

from __future__ import annotations

from typing import Any

from .costs import DEFAULT_CLAIM_PRIOR, DEFAULT_EVIDENCE_RATIO, format_number


def _one_line(value: Any) -> str:
    return " ".join(str(value or "").split())


def _note(item: dict[str, Any]) -> str:
    return f" | note: {_one_line(item['note'])}" if item.get("note") else ""


def _node_line(node: dict[str, Any], state_of_test: str = "") -> str:
    node_type = str(node.get("type"))
    details = []
    if "prior" in node and node["prior"] != DEFAULT_CLAIM_PRIOR.get(node_type):
        details.append(f"prior {format_number(node['prior'])}")
    if state_of_test:
        details.append(state_of_test)
    if node.get("exhausted"):
        details.append(_one_line(f"exhausted: {node.get('exhaustion_reason') or 'no reason given'}"))
    detail = f" ({'; '.join(details)})" if details else ""
    source = f" [{_one_line(node['source'])}]" if node.get("source") else ""
    return f"- {node.get('id')} {node_type}{detail}: {_one_line(node.get('text'))}{source}{_note(node)}"


def _edge_line(edge: dict[str, Any]) -> str:
    source, target = edge.get("from"), edge.get("to")
    default_ratio = DEFAULT_EVIDENCE_RATIO.get(str(edge.get("type")))
    ratio = f"(lr {format_number(edge['likelihood_ratio'])})" if "likelihood_ratio" in edge and edge["likelihood_ratio"] != default_ratio else ""
    answer_kind = f"({edge['answer_kind']})" if "answer_kind" in edge else ""
    return f"- {source} -{edge.get('type')}{ratio}{answer_kind}-> {target}{_note(edge)}"


def _group_line(group: dict[str, Any]) -> str:
    edge_ids = ", ".join(str(edge_id) for edge_id in group.get("edges") or [])
    if "joint_probability" in group:
        weight = f" joint {format_number(group['joint_probability'])}"
    elif "likelihood_ratio" in group:
        weight = f" lr {format_number(group['likelihood_ratio'])}"
    else:
        weight = ""
    return f"- {group.get('id')} [{edge_ids}]{weight}{_note(group)}"


def _exclusive_set_line(exclusive_set: dict[str, Any]) -> str:
    members = ", ".join(str(member) for member in exclusive_set.get("members") or [])
    return f"- {exclusive_set.get('id')} [{members}]{_note(exclusive_set)}"


def index_document(state: dict[str, Any]) -> str:
    nodes = [node for node in state.get("nodes", []) if isinstance(node, dict)]
    edges = [edge for edge in state.get("edges", []) if isinstance(edge, dict)]
    groups = [group for group in state.get("factors") or [] if isinstance(group, dict)]

    tests_with_results = {edge.get("from") for edge in edges if edge.get("type") == "yields"}
    premise_backed = {edge.get("to") for edge in edges if edge.get("type") == "premise_of"}
    # A ruled-out hypothesis is settled, not open.
    ruled_out = {edge.get("to") for edge in edges if edge.get("type") == "rules_out"}

    def test_state(node: dict[str, Any]) -> str:
        if "not_run" in node:
            return f"not run: {_one_line(node['not_run'])}"
        return "" if node.get("id") in tests_with_results else "no result"

    def is_open(node: dict[str, Any]) -> bool:
        if node.get("type") == "hypothesis":
            return node.get("id") not in premise_backed and node.get("id") not in ruled_out and not node.get("exhausted")
        return node.get("type") == "test" and bool(test_state(node))

    def lines_of(selected: list[dict[str, Any]]) -> list[str]:
        return [_node_line(node, test_state(node) if node.get("type") == "test" else "") for node in selected]

    goals = [node for node in nodes if node.get("type") == "goal"]
    open_nodes = [node for node in nodes if is_open(node)]
    other_nodes = [node for node in nodes if node.get("type") != "goal" and not is_open(node)]

    summary = state.get("summary") if isinstance(state.get("summary"), dict) else {}
    header = [
        *lines_of(goals),
        *([f"Answer: {_one_line(summary['answer'])}"] if summary.get("answer") else []),
    ]
    sections = [
        ("# Reasoning graph index", header),
        ("## Open", lines_of(open_nodes) or ["- nothing open"]),
        ("## Nodes", lines_of(other_nodes)),
        ("## Edges", [_edge_line(edge) for edge in edges]),
        ("## Groups", [_group_line(group) for group in groups]),
        ("## Exclusive sets", [_exclusive_set_line(item) for item in state.get("exclusive_sets") or [] if isinstance(item, dict)]),
    ]
    return "\n\n".join("\n".join([title, *lines]) for title, lines in sections if lines) + "\n"
