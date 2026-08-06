"""Validation for the JSON contract consumed by Python Graph Study."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .ontology import EDGE_RELATIONS, NODE_KINDS


class GraphValidationError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def validate_graph_payload(payload: Any) -> None:
    """Raise GraphValidationError when payload violates the stable schema."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        raise GraphValidationError(["Graph payload must be a JSON object."])
    if payload.get("directed") is not True:
        errors.append("directed must be true")
    if payload.get("multigraph") is not True:
        errors.append("multigraph must be true")
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        errors.append("metadata must be an object")
    elif metadata.get("edge_direction") != "dependent_to_dependency":
        errors.append("metadata.edge_direction must be dependent_to_dependency")
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        errors.append("summary must be an object")

    nodes = payload.get("nodes")
    edges = payload.get("edges")
    if not isinstance(nodes, list):
        errors.append("nodes must be an array")
        nodes = []
    if not isinstance(edges, list):
        errors.append("edges must be an array")
        edges = []

    node_ids: set[str] = set()
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"nodes[{index}] must be an object")
            continue
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id:
            errors.append(f"nodes[{index}].id must be a non-empty string")
        elif node_id in node_ids:
            errors.append(f"duplicate node id: {node_id}")
        else:
            node_ids.add(node_id)
        if node.get("kind") not in NODE_KINDS:
            errors.append(f"nodes[{index}].kind is not in the ontology")

    pair_keys: dict[tuple[str, str], set[int]] = defaultdict(set)
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            errors.append(f"edges[{index}] must be an object")
            continue
        source = edge.get("source")
        target = edge.get("target")
        key = edge.get("key")
        if source not in node_ids:
            errors.append(f"edges[{index}].source does not name a node: {source}")
        if target not in node_ids:
            errors.append(f"edges[{index}].target does not name a node: {target}")
        if not isinstance(key, int) or key < 0:
            errors.append(f"edges[{index}].key must be a non-negative integer")
        elif isinstance(source, str) and isinstance(target, str):
            pair = (source, target)
            if key in pair_keys[pair]:
                errors.append(f"duplicate edge key {key} for {source} -> {target}")
            pair_keys[pair].add(key)
        if edge.get("relation") not in EDGE_RELATIONS:
            errors.append(f"edges[{index}].relation is not in the ontology")

    for (source, target), keys in pair_keys.items():
        if keys != set(range(len(keys))):
            errors.append(f"edge keys are not contiguous for {source} -> {target}")

    if isinstance(summary, dict):
        if summary.get("nodes") != len(nodes):
            errors.append("summary.nodes does not match nodes length")
        if summary.get("edges") != len(edges):
            errors.append("summary.edges does not match edges length")

    if errors:
        raise GraphValidationError(errors)
