"""Build schema-stable directed multigraphs from Python repositories."""

from .analyzer import analyze_bundle, analyze_repository
from .model import GraphData, GraphEdge, GraphNode
from .ontology import EDGE_RELATIONS, NODE_KINDS, EdgeRelation, NodeKind
from .source import (
    AnalysisLimits,
    RepositoryBundle,
    RepositoryValidationError,
    load_repository,
)

__all__ = [
    "EDGE_RELATIONS",
    "NODE_KINDS",
    "AnalysisLimits",
    "EdgeRelation",
    "GraphData",
    "GraphEdge",
    "GraphNode",
    "NodeKind",
    "RepositoryBundle",
    "RepositoryValidationError",
    "analyze_bundle",
    "analyze_repository",
    "load_repository",
]

__version__ = "0.1.0"
