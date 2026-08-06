"""Serializable graph model independent of NetworkX."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class GraphNode:
    id: str
    kind: str
    name: str
    qualified_name: str
    file_path: str | None = None
    is_external: bool = False
    line: int | None = None
    column: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "file_path": self.file_path,
            "is_external": self.is_external,
        }
        if self.line is not None:
            payload["line"] = self.line
        if self.column is not None:
            payload["column"] = self.column
        payload.update(self.attributes)
        return payload


@dataclass(slots=True)
class GraphEdge:
    source: str
    target: str
    key: int
    relation: str
    file_path: str | None = None
    line: int | None = None
    column: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source": self.source,
            "target": self.target,
            "key": self.key,
            "relation": self.relation,
        }
        if self.file_path is not None:
            payload["file_path"] = self.file_path
        if self.line is not None:
            payload["line"] = self.line
        if self.column is not None:
            payload["column"] = self.column
        payload.update(self.attributes)
        return payload


@dataclass(slots=True)
class GraphData:
    metadata: dict[str, Any]
    summary: dict[str, Any]
    nodes: list[GraphNode]
    edges: list[GraphEdge]

    def to_dict(self) -> dict[str, Any]:
        return {
            "directed": True,
            "multigraph": True,
            "metadata": self.metadata,
            "summary": self.summary,
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }

    def to_networkx(self):
        """Return a NetworkX MultiDiGraph when the optional extra is installed."""
        try:
            import networkx as nx  # noqa: PLC0415 - optional dependency
        except ImportError as error:  # pragma: no cover - depends on optional extra
            raise RuntimeError(
                "NetworkX is optional. Install pyrepo-multigraph[networkx]."
            ) from error

        graph = nx.MultiDiGraph(**self.metadata)
        for node in self.nodes:
            payload = node.to_dict()
            node_id = payload.pop("id")
            graph.add_node(node_id, **payload)
        for edge in self.edges:
            payload = edge.to_dict()
            source = payload.pop("source")
            target = payload.pop("target")
            key = payload.pop("key")
            graph.add_edge(source, target, key=key, **payload)
        return graph
