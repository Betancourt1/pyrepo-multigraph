"""The stable graph vocabulary shared with Python Graph Study."""

from __future__ import annotations

from enum import StrEnum


class NodeKind(StrEnum):
    PROJECT = "project"
    DISTRIBUTION = "distribution"
    PACKAGE = "package"
    MODULE = "module"
    FILE = "file"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    VARIABLE = "variable"
    UNRESOLVED_SYMBOL = "unresolved_symbol"


class EdgeRelation(StrEnum):
    CONTAINS = "CONTAINS"
    IMPLEMENTS = "IMPLEMENTS"
    DECLARES = "DECLARES"
    IMPORTS_MODULE = "IMPORTS_MODULE"
    IMPORTS_SYMBOL = "IMPORTS_SYMBOL"
    ALIASES = "ALIASES"
    INHERITS_FROM = "INHERITS_FROM"
    DECORATED_BY = "DECORATED_BY"
    PARAMETER_OF = "PARAMETER_OF"
    READS = "READS"
    WRITES = "WRITES"
    CALLS = "CALLS"
    INSTANTIATES = "INSTANTIATES"
    PASSES_AS_ARGUMENT = "PASSES_AS_ARGUMENT"
    ACCESSES_ATTRIBUTE = "ACCESSES_ATTRIBUTE"
    RETURNS = "RETURNS"
    RAISES = "RAISES"
    CATCHES = "CATCHES"


NODE_KINDS = tuple(kind.value for kind in NodeKind)
EDGE_RELATIONS = tuple(relation.value for relation in EdgeRelation)
