"""Command-line interface for repository ingestion and graph inspection."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .analyzer import analyze_repository
from .ontology import EDGE_RELATIONS, NODE_KINDS
from .source import AnalysisLimits, RepositoryValidationError
from .validation import GraphValidationError, validate_graph_payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyrepo-multigraph",
        description="Build a directed multigraph from a Python repository.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="Ingest a repository and emit JSON.")
    build.add_argument(
        "source", help="Local directory, owner/repo, or public repository URL."
    )
    build.add_argument("--ref", help="Remote branch, tag, or ref to shallow-clone.")
    build.add_argument(
        "-o", "--output", default="-", help="Output file or - for stdout."
    )
    build.add_argument(
        "--indent",
        type=int,
        default=2,
        help="JSON indentation; use 0 for compact JSON.",
    )
    build.add_argument("--max-files", type=_non_negative_int, default=36)
    build.add_argument("--max-file-bytes", type=_non_negative_int, default=200_000)
    build.add_argument("--max-total-bytes", type=_non_negative_int, default=1_500_000)

    validate = subparsers.add_parser("validate", help="Validate a graph JSON file.")
    validate.add_argument("graph", type=Path)

    stats = subparsers.add_parser(
        "stats", help="Print the summary from a graph JSON file."
    )
    stats.add_argument("graph", type=Path)

    ontology = subparsers.add_parser(
        "ontology", help="Print the stable graph vocabulary."
    )
    ontology.add_argument("--compact", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "build":
            return _build(args)
        if args.command == "validate":
            payload = _read_json(args.graph)
            validate_graph_payload(payload)
            print(
                json.dumps(
                    {
                        "valid": True,
                        "schema_version": payload["metadata"].get("schema_version"),
                        "nodes": len(payload["nodes"]),
                        "edges": len(payload["edges"]),
                    }
                )
            )
            return 0
        if args.command == "stats":
            payload = _read_json(args.graph)
            validate_graph_payload(payload)
            print(json.dumps(payload["summary"], indent=2, sort_keys=True))
            return 0
        if args.command == "ontology":
            print(
                json.dumps(
                    {"node_kinds": NODE_KINDS, "edge_relations": EDGE_RELATIONS},
                    indent=None if args.compact else 2,
                )
            )
            return 0
    except (
        OSError,
        json.JSONDecodeError,
        RepositoryValidationError,
        GraphValidationError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 2


def _build(args: argparse.Namespace) -> int:
    limits = AnalysisLimits(
        max_files=_limit(args.max_files),
        max_file_bytes=_limit(args.max_file_bytes),
        max_total_bytes=_limit(args.max_total_bytes),
    )
    graph = analyze_repository(args.source, ref=args.ref, limits=limits)
    payload = graph.to_dict()
    validate_graph_payload(payload)
    serialized = json.dumps(
        payload,
        indent=None if args.indent == 0 else args.indent,
        sort_keys=False,
    )
    if args.output == "-":
        print(serialized)
    else:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(serialized + "\n", encoding="utf-8")
        print(
            f"wrote {len(graph.nodes)} nodes and {len(graph.edges)} edges to {output}",
            file=sys.stderr,
        )
    return 0


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _limit(value: int) -> int | None:
    return None if value == 0 else value


def _non_negative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive integer")
    return parsed


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
