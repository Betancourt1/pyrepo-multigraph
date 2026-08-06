"""AST-based construction of the directed Python repository multigraph."""

from __future__ import annotations

import ast
import builtins
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .model import GraphData, GraphEdge, GraphNode
from .ontology import EdgeRelation, NodeKind
from .source import AnalysisLimits, RepositoryBundle, load_repository

BUILTINS = frozenset(dir(builtins))


@dataclass(slots=True)
class Scope:
    id: str
    qualified_name: str
    kind: str
    module_name: str
    package_name: str
    parent: Scope | None
    symbols: dict[str, str] = field(default_factory=dict)
    imports: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class PendingReference:
    source: str
    relation: str
    expression: str
    scope: Scope
    file_path: str
    line: int
    column: int
    attributes: dict[str, Any] = field(default_factory=dict)


def analyze_repository(
    source: str | Path,
    *,
    ref: str | None = None,
    limits: AnalysisLimits | None = None,
) -> GraphData:
    """Ingest and analyze a local or public remote Python repository."""
    return analyze_bundle(load_repository(source, ref=ref, limits=limits))


def analyze_bundle(bundle: RepositoryBundle) -> GraphData:
    """Build a graph from an already materialized source bundle."""
    return GraphBuilder(bundle).build()


class GraphBuilder:
    def __init__(self, bundle: RepositoryBundle) -> None:
        self.bundle = bundle
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []
        self.edge_keys: dict[tuple[str, str], int] = {}
        self.definitions: dict[str, str] = {}
        self.modules: dict[str, str] = {}
        self.pending: list[PendingReference] = []
        self.parse_errors: list[dict[str, Any]] = []
        self.project_id = f"project:{bundle.identity.slug}"
        self.distribution_id = f"distribution:{bundle.identity.slug}"

    def build(self) -> GraphData:
        self.add_node(
            GraphNode(
                id=self.project_id,
                kind=NodeKind.PROJECT,
                name=self.bundle.identity.name,
                qualified_name=self.bundle.identity.slug,
            )
        )
        self.add_node(
            GraphNode(
                id=self.distribution_id,
                kind=NodeKind.DISTRIBUTION,
                name=self.bundle.identity.name,
                qualified_name=self.bundle.identity.slug,
            )
        )
        self.add_edge(self.project_id, self.distribution_id, EdgeRelation.CONTAINS)
        self._register_structure()

        parsed_files = 0
        for source_file in self.bundle.files:
            module_name = module_name_from_path(
                source_file.path, self.bundle.identity.name
            )
            try:
                tree = ast.parse(
                    source_file.content,
                    filename=source_file.path,
                    type_comments=True,
                )
                _ModuleAnalyzer(
                    builder=self,
                    file_path=source_file.path,
                    module_name=module_name,
                    is_package=source_file.path.endswith("/__init__.py")
                    or source_file.path == "__init__.py",
                ).visit(tree)
                parsed_files += 1
            except (SyntaxError, ValueError) as error:
                self.parse_errors.append(
                    {
                        "file_path": source_file.path,
                        "error": str(error),
                        "line": getattr(error, "lineno", None),
                        "column": getattr(error, "offset", None),
                    }
                )

        self._resolve_pending()
        nodes = sorted(self.nodes.values(), key=lambda node: node.id)
        edges = sorted(
            self.edges,
            key=lambda edge: (edge.source, edge.target, edge.key),
        )
        node_kinds = _count_by(node.kind for node in nodes)
        edge_relations = _count_by(edge.relation for edge in edges)
        metadata = {
            "schema_version": "1.1",
            "analyzer": "pyrepo-multigraph",
            "repository": {
                "source": self.bundle.source,
                "provider": self.bundle.identity.provider,
                "owner": self.bundle.identity.owner,
                "name": self.bundle.identity.name,
                "commit_sha": self.bundle.commit_sha,
                "commit_datetime": self.bundle.commit_datetime,
                "default_branch": self.bundle.default_branch,
                "language": "Python",
                "stars": 0,
                "remote_url": self.bundle.remote_url,
            },
            "validation": {
                "authentic_python_repository": True,
                "python_files_discovered": self.bundle.python_file_count,
                "python_files_parsed": parsed_files,
                "manifest_files": self.bundle.manifest_files,
                "truncated": self.bundle.truncated,
                "skipped_files": self.bundle.skipped_files,
            },
            "python_files_discovered": self.bundle.python_file_count,
            "python_files_parsed": parsed_files,
            "parse_errors": self.parse_errors,
            "edge_direction": "dependent_to_dependency",
        }
        summary = {
            "nodes": len(nodes),
            "edges": len(edges),
            "node_kinds": node_kinds,
            "edge_relations": edge_relations,
            "python_files_discovered": self.bundle.python_file_count,
            "python_files_parsed": parsed_files,
            "parse_error_count": len(self.parse_errors),
        }
        return GraphData(metadata=metadata, summary=summary, nodes=nodes, edges=edges)

    def _register_structure(self) -> None:
        package_paths: set[str] = set()
        for source_file in self.bundle.files:
            parts = source_file.path.split("/")
            for depth in range(1, len(parts)):
                package_paths.add("/".join(parts[:depth]))

        for package_path in sorted(
            package_paths, key=lambda value: (value.count("/"), value)
        ):
            qualified_name = package_path.replace("/", ".")
            package_id = f"package:{qualified_name}"
            self.add_node(
                GraphNode(
                    id=package_id,
                    kind=NodeKind.PACKAGE,
                    name=package_path.rsplit("/", 1)[-1],
                    qualified_name=qualified_name,
                    attributes={
                        "is_namespace": not any(
                            source_file.path == f"{package_path}/__init__.py"
                            for source_file in self.bundle.files
                        )
                    },
                )
            )
            parent_path = package_path.rsplit("/", 1)[0] if "/" in package_path else ""
            parent_id = (
                f"package:{parent_path.replace('/', '.')}"
                if parent_path
                else self.distribution_id
            )
            self.add_edge(parent_id, package_id, EdgeRelation.CONTAINS)

        for source_file in self.bundle.files:
            file_id = f"file:{source_file.path}"
            module_name = module_name_from_path(
                source_file.path, self.bundle.identity.name
            )
            module_id = f"module:{module_name}"
            self.modules[module_name] = module_id
            self.definitions[module_name] = module_id
            self.add_node(
                GraphNode(
                    id=file_id,
                    kind=NodeKind.FILE,
                    name=source_file.path.rsplit("/", 1)[-1],
                    qualified_name=source_file.path,
                    file_path=source_file.path,
                )
            )
            self.add_node(
                GraphNode(
                    id=module_id,
                    kind=NodeKind.MODULE,
                    name=module_name.rsplit(".", 1)[-1],
                    qualified_name=module_name,
                    file_path=source_file.path,
                )
            )
            self.add_edge(self.project_id, file_id, EdgeRelation.CONTAINS)
            self.add_edge(file_id, module_id, EdgeRelation.IMPLEMENTS)
            parent_path = (
                source_file.path.rsplit("/", 1)[0] if "/" in source_file.path else ""
            )
            parent_id = (
                f"package:{parent_path.replace('/', '.')}"
                if parent_path
                else self.distribution_id
            )
            self.add_edge(parent_id, module_id, EdgeRelation.CONTAINS)

    def register_definition(
        self,
        scope: Scope,
        name: str,
        qualified_name: str,
        node_id: str,
        *,
        file_path: str,
        line: int,
        column: int,
    ) -> None:
        scope.symbols[name] = node_id
        self.definitions[qualified_name] = node_id
        self.add_edge(
            scope.id,
            node_id,
            EdgeRelation.DECLARES,
            file_path=file_path,
            line=line,
            column=column,
        )

    def ensure_variable(
        self,
        name: str,
        variable_kind: str,
        scope: Scope,
        *,
        file_path: str,
        line: int,
        column: int,
    ) -> str:
        existing = scope.symbols.get(name)
        if existing and self.nodes[existing].kind == NodeKind.VARIABLE:
            return existing
        qualified_name = f"{scope.qualified_name}.{name}"
        node_id = f"variable:{qualified_name}"
        self.add_node(
            GraphNode(
                id=node_id,
                kind=NodeKind.VARIABLE,
                name=name,
                qualified_name=qualified_name,
                file_path=file_path,
                line=line,
                column=column,
                attributes={"variable_kind": variable_kind},
            )
        )
        self.register_definition(
            scope,
            name,
            qualified_name,
            node_id,
            file_path=file_path,
            line=line,
            column=column,
        )
        return node_id

    def add_pending(
        self,
        source: str,
        relation: str | EdgeRelation,
        expression: str,
        scope: Scope,
        *,
        file_path: str,
        line: int,
        column: int,
        **attributes: Any,
    ) -> None:
        self.pending.append(
            PendingReference(
                source=source,
                relation=str(relation),
                expression=expression,
                scope=scope,
                file_path=file_path,
                line=line,
                column=column,
                attributes=attributes,
            )
        )

    def _resolve_pending(self) -> None:
        for reference in self.pending:
            target = self._resolve_expression(reference.expression, reference.scope)
            relation = reference.relation
            if (
                relation == EdgeRelation.CALLS
                and self.nodes.get(target)
                and self.nodes[target].kind == NodeKind.CLASS
            ):
                relation = EdgeRelation.INSTANTIATES
            self.add_edge(
                reference.source,
                target,
                relation,
                file_path=reference.file_path,
                line=reference.line,
                column=reference.column,
                **reference.attributes,
            )

    def _resolve_expression(self, raw_expression: str, scope: Scope) -> str:
        expression = "".join(raw_expression.split())
        if not expression:
            expression = "<dynamic>"
        first, *remainder = expression.split(".")
        imported = _find_import(first, scope)
        if imported:
            expression = ".".join([imported, *remainder])

        exact = self.definitions.get(expression) or self.modules.get(expression)
        if exact:
            return exact

        if "." not in expression:
            lexical = _find_symbol(expression, scope)
            if lexical:
                return lexical
            module_definition = self.definitions.get(
                f"{scope.module_name}.{expression}"
            )
            if module_definition:
                return module_definition
            if expression in BUILTINS:
                return self._unresolved(
                    f"builtins.{expression}", scope.module_name, is_external=True
                )

        if expression.startswith(("self.", "cls.")):
            class_scope = _nearest_class_scope(scope)
            attribute = expression.split(".", 1)[1]
            if class_scope:
                target = self.definitions.get(
                    f"{class_scope.qualified_name}.{attribute}"
                )
                if target:
                    return target

        suffix_matches = {
            node_id
            for qualified_name, node_id in self.definitions.items()
            if qualified_name.endswith(f".{expression}")
        }
        if len(suffix_matches) == 1:
            return next(iter(suffix_matches))
        return self._unresolved(
            expression,
            scope.module_name,
            is_external=bool(imported) or self._has_external_prefix(expression),
        )

    def _has_external_prefix(self, expression: str) -> bool:
        parts = expression.split(".")
        for depth in range(len(parts), 0, -1):
            node = self.nodes.get(f"module:{'.'.join(parts[:depth])}")
            if node:
                return node.is_external
        return False

    def external_module(self, name: str) -> str:
        internal = self.modules.get(name)
        if internal:
            return internal
        node_id = f"module:{name}"
        self.add_node(
            GraphNode(
                id=node_id,
                kind=NodeKind.MODULE,
                name=name.rsplit(".", 1)[-1],
                qualified_name=name,
                is_external=True,
            )
        )
        self.definitions[name] = node_id
        return node_id

    def _unresolved(
        self, expression: str, module_name: str, *, is_external: bool = False
    ) -> str:
        qualified_name = (
            expression if "." in expression else f"{module_name}.{expression}"
        )
        node_id = f"unresolved:{qualified_name}"
        self.add_node(
            GraphNode(
                id=node_id,
                kind=NodeKind.UNRESOLVED_SYMBOL,
                name=expression.rsplit(".", 1)[-1],
                qualified_name=qualified_name,
                is_external=is_external,
            )
        )
        return node_id

    def add_node(self, node: GraphNode) -> None:
        existing = self.nodes.get(node.id)
        if existing is None:
            self.nodes[node.id] = node
            return
        existing.attributes.update(node.attributes)
        if existing.file_path is None and node.file_path is not None:
            existing.file_path = node.file_path
            existing.line = node.line
            existing.column = node.column
        existing.is_external = existing.is_external and node.is_external

    def add_edge(
        self,
        source: str,
        target: str,
        relation: str | EdgeRelation,
        *,
        file_path: str | None = None,
        line: int | None = None,
        column: int | None = None,
        **attributes: Any,
    ) -> None:
        pair = (source, target)
        key = self.edge_keys.get(pair, 0)
        self.edge_keys[pair] = key + 1
        self.edges.append(
            GraphEdge(
                source=source,
                target=target,
                key=key,
                relation=str(relation),
                file_path=file_path,
                line=line,
                column=column,
                attributes=attributes,
            )
        )


class _ModuleAnalyzer(ast.NodeVisitor):
    def __init__(
        self,
        *,
        builder: GraphBuilder,
        file_path: str,
        module_name: str,
        is_package: bool,
    ) -> None:
        self.builder = builder
        self.file_path = file_path
        package_name = module_name if is_package else module_name.rpartition(".")[0]
        self.scope = Scope(
            id=f"module:{module_name}",
            qualified_name=module_name,
            kind=NodeKind.MODULE,
            module_name=module_name,
            package_name=package_name,
            parent=None,
        )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        parent = self.scope
        qualified_name = f"{parent.qualified_name}.{node.name}"
        class_id = f"class:{qualified_name}"
        self.builder.add_node(
            GraphNode(
                id=class_id,
                kind=NodeKind.CLASS,
                name=node.name,
                qualified_name=qualified_name,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )
        )
        self.builder.register_definition(
            parent,
            node.name,
            qualified_name,
            class_id,
            file_path=self.file_path,
            line=node.lineno,
            column=node.col_offset,
        )
        for base in node.bases:
            self._pending_for_node(class_id, EdgeRelation.INHERITS_FROM, base, parent)
        for decorator in node.decorator_list:
            self._pending_for_node(
                class_id, EdgeRelation.DECORATED_BY, decorator, parent
            )

        self.scope = Scope(
            id=class_id,
            qualified_name=qualified_name,
            kind=NodeKind.CLASS,
            module_name=parent.module_name,
            package_name=parent.package_name,
            parent=parent,
        )
        self._visit_statements(node.body)
        self.scope = parent

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        parent = self.scope
        qualified_name = f"{parent.qualified_name}.{node.name}"
        kind = NodeKind.METHOD if parent.kind == NodeKind.CLASS else NodeKind.FUNCTION
        function_id = f"{kind}:{qualified_name}"
        parameters = list(_function_parameters(node.args))
        self.builder.add_node(
            GraphNode(
                id=function_id,
                kind=kind,
                name=node.name,
                qualified_name=qualified_name,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
                attributes={
                    "signature": f"({', '.join(parameter.arg for parameter in parameters)})",
                    "is_async": isinstance(node, ast.AsyncFunctionDef),
                },
            )
        )
        self.builder.register_definition(
            parent,
            node.name,
            qualified_name,
            function_id,
            file_path=self.file_path,
            line=node.lineno,
            column=node.col_offset,
        )
        for decorator in node.decorator_list:
            self._pending_for_node(
                function_id, EdgeRelation.DECORATED_BY, decorator, parent
            )
        for default in [*node.args.defaults, *[d for d in node.args.kw_defaults if d]]:
            self.visit(default)

        self.scope = Scope(
            id=function_id,
            qualified_name=qualified_name,
            kind=kind,
            module_name=parent.module_name,
            package_name=parent.package_name,
            parent=parent,
        )
        for parameter in parameters:
            variable_id = self.builder.ensure_variable(
                parameter.arg,
                "parameter",
                self.scope,
                file_path=self.file_path,
                line=parameter.lineno,
                column=parameter.col_offset,
            )
            self.builder.add_edge(
                variable_id,
                function_id,
                EdgeRelation.PARAMETER_OF,
                file_path=self.file_path,
                line=parameter.lineno,
                column=parameter.col_offset,
            )
        self._visit_statements(node.body)
        self.scope = parent

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            bound_name = alias.asname or alias.name.split(".", 1)[0]
            imported_name = alias.name if alias.asname else bound_name
            target_id = self.builder.external_module(alias.name)
            variable_id = self.builder.ensure_variable(
                bound_name,
                "import",
                self.scope,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )
            self.scope.imports[bound_name] = imported_name
            self.builder.add_edge(
                self.scope.id,
                target_id,
                EdgeRelation.IMPORTS_MODULE,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
                alias=alias.asname,
            )
            self.builder.add_edge(
                variable_id,
                target_id,
                EdgeRelation.ALIASES,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = _resolve_import_from(
            module=node.module,
            level=node.level,
            package_name=self.scope.package_name,
        )
        if any(alias.name == "*" for alias in node.names):
            target = self.builder.external_module(base or "<relative>")
            self.builder.add_edge(
                self.scope.id,
                target,
                EdgeRelation.IMPORTS_MODULE,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
                wildcard=True,
            )
            return
        for alias in node.names:
            target_name = f"{base}.{alias.name}".strip(".")
            bound_name = alias.asname or alias.name
            variable_id = self.builder.ensure_variable(
                bound_name,
                "import",
                self.scope,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )
            self.scope.imports[bound_name] = target_name
            self.builder.add_pending(
                self.scope.id,
                EdgeRelation.IMPORTS_SYMBOL,
                target_name,
                self.scope,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )
            self.builder.add_pending(
                variable_id,
                EdgeRelation.ALIASES,
                target_name,
                self.scope,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._write_target(target)
        self.visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._write_target(node.target)
        if node.value:
            self.visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        expression = _expression_name(node.target)
        if expression:
            self._add_pending(EdgeRelation.READS, expression, node.target)
        self._write_target(node.target)
        self.visit(node.value)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self._write_target(node.target)
        self.visit(node.value)

    def visit_For(self, node: ast.For) -> None:
        self._visit_for(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_for(node)

    def _visit_for(self, node: ast.For | ast.AsyncFor) -> None:
        self._write_target(node.target, binding="iteration")
        self.visit(node.iter)
        self._visit_statements(node.body)
        self._visit_statements(node.orelse)

    def visit_With(self, node: ast.With) -> None:
        self._visit_with(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self._visit_with(node)

    def _visit_with(self, node: ast.With | ast.AsyncWith) -> None:
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars:
                self._write_target(item.optional_vars, binding="context_manager")
        self._visit_statements(node.body)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type:
            self._pending_for_node(
                self.scope.id, EdgeRelation.CATCHES, node.type, self.scope
            )
        if node.name:
            variable_id = self.builder.ensure_variable(
                node.name,
                "local",
                self.scope,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
            )
            self.builder.add_edge(
                self.scope.id,
                variable_id,
                EdgeRelation.WRITES,
                file_path=self.file_path,
                line=node.lineno,
                column=node.col_offset,
                binding="exception",
            )
        self._visit_statements(node.body)

    def visit_Return(self, node: ast.Return) -> None:
        if node.value:
            self._pending_for_node(
                self.scope.id, EdgeRelation.RETURNS, node.value, self.scope
            )
            self.visit(node.value)

    def visit_Raise(self, node: ast.Raise) -> None:
        if node.exc:
            self._pending_for_node(
                self.scope.id, EdgeRelation.RAISES, node.exc, self.scope
            )
            self.visit(node.exc)
        if node.cause:
            self.visit(node.cause)

    def visit_Call(self, node: ast.Call) -> None:
        expression = _expression_name(node.func) or "<dynamic>"
        self._add_pending(EdgeRelation.CALLS, expression, node)
        self.visit(node.func)
        for argument in node.args:
            argument_expression = _expression_name(argument)
            if argument_expression:
                self._add_pending(
                    EdgeRelation.PASSES_AS_ARGUMENT,
                    argument_expression,
                    argument,
                )
            self.visit(argument)
        for keyword in node.keywords:
            argument_expression = _expression_name(keyword.value)
            if argument_expression:
                self._add_pending(
                    EdgeRelation.PASSES_AS_ARGUMENT,
                    argument_expression,
                    keyword.value,
                    keyword=keyword.arg,
                )
            self.visit(keyword.value)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Load):
            expression = _expression_name(node)
            if expression:
                self._add_pending(EdgeRelation.ACCESSES_ATTRIBUTE, expression, node)
        self.visit(node.value)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self._add_pending(EdgeRelation.READS, node.id, node)
        elif isinstance(node.ctx, ast.Store):
            self._write_target(node)

    def _write_target(self, target: ast.AST, **attributes: Any) -> None:
        if isinstance(target, ast.Name):
            variable_kind = self._variable_kind(target.id)
            variable_id = self.builder.ensure_variable(
                target.id,
                variable_kind,
                self.scope,
                file_path=self.file_path,
                line=target.lineno,
                column=target.col_offset,
            )
            self.builder.add_edge(
                self.scope.id,
                variable_id,
                EdgeRelation.WRITES,
                file_path=self.file_path,
                line=target.lineno,
                column=target.col_offset,
                **attributes,
            )
            return
        if isinstance(target, ast.Attribute):
            expression = _expression_name(target)
            if expression and expression.startswith(("self.", "cls.")):
                class_scope = _nearest_class_scope(self.scope)
                if class_scope:
                    attribute_name = expression.split(".", 1)[1]
                    variable_id = self.builder.ensure_variable(
                        attribute_name,
                        "instance_attribute"
                        if expression.startswith("self.")
                        else "class_attribute",
                        class_scope,
                        file_path=self.file_path,
                        line=target.lineno,
                        column=target.col_offset,
                    )
                    self.builder.add_edge(
                        self.scope.id,
                        variable_id,
                        EdgeRelation.WRITES,
                        file_path=self.file_path,
                        line=target.lineno,
                        column=target.col_offset,
                        **attributes,
                    )
                    return
            if expression:
                self._add_pending(EdgeRelation.WRITES, expression, target, **attributes)
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self._write_target(element, **attributes)
            return
        if isinstance(target, ast.Starred):
            self._write_target(target.value, **attributes)

    def _variable_kind(self, name: str) -> str:
        if name.isupper() and any(character.isalpha() for character in name):
            return "constant"
        if self.scope.kind == NodeKind.MODULE:
            return "global"
        if self.scope.kind == NodeKind.CLASS:
            return "class_attribute"
        return "local"

    def _pending_for_node(
        self,
        source: str,
        relation: EdgeRelation,
        node: ast.AST,
        scope: Scope,
    ) -> None:
        expression = _expression_name(node) or "<dynamic>"
        self.builder.add_pending(
            source,
            relation,
            expression,
            scope,
            file_path=self.file_path,
            line=getattr(node, "lineno", 1),
            column=getattr(node, "col_offset", 0),
        )

    def _add_pending(
        self,
        relation: EdgeRelation,
        expression: str,
        node: ast.AST,
        **attributes: Any,
    ) -> None:
        self.builder.add_pending(
            self.scope.id,
            relation,
            expression,
            self.scope,
            file_path=self.file_path,
            line=getattr(node, "lineno", 1),
            column=getattr(node, "col_offset", 0),
            **attributes,
        )

    def _visit_statements(self, statements: Iterable[ast.stmt]) -> None:
        for statement in statements:
            self.visit(statement)


def module_name_from_path(path: str, fallback: str) -> str:
    parts = path.removesuffix(".py").split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) or fallback.replace("-", "_")


def _resolve_import_from(*, module: str | None, level: int, package_name: str) -> str:
    if level == 0:
        return module or ""
    package_parts = [part for part in package_name.split(".") if part]
    ascents = max(0, level - 1)
    if ascents:
        package_parts = package_parts[: max(0, len(package_parts) - ascents)]
    if module:
        package_parts.extend(module.split("."))
    return ".".join(package_parts)


def _function_parameters(arguments: ast.arguments) -> Iterable[ast.arg]:
    yield from arguments.posonlyargs
    yield from arguments.args
    if arguments.vararg:
        yield arguments.vararg
    yield from arguments.kwonlyargs
    if arguments.kwarg:
        yield arguments.kwarg


def _expression_name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _expression_name(node.value)
        return f"{base}.{node.attr}" if base else None
    if isinstance(node, ast.Call):
        return _expression_name(node.func)
    if isinstance(node, ast.Subscript):
        return _expression_name(node.value)
    return None


def _find_symbol(name: str, scope: Scope) -> str | None:
    current: Scope | None = scope
    while current:
        if name in current.symbols:
            return current.symbols[name]
        current = current.parent
    return None


def _find_import(name: str, scope: Scope) -> str | None:
    current: Scope | None = scope
    while current:
        if name in current.imports:
            return current.imports[name]
        current = current.parent
    return None


def _nearest_class_scope(scope: Scope) -> Scope | None:
    current: Scope | None = scope
    while current:
        if current.kind == NodeKind.CLASS:
            return current
        current = current.parent
    return None


def _count_by(values: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(str(value) for value in values).items()))
