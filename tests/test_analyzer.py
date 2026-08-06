from __future__ import annotations

import unittest
from pathlib import Path

from pyrepo_multigraph import analyze_repository
from pyrepo_multigraph.validation import validate_graph_payload

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project"


class AnalyzerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.graph = analyze_repository(FIXTURE)
        cls.payload = cls.graph.to_dict()

    def test_emits_site_compatible_contract(self) -> None:
        validate_graph_payload(self.payload)
        self.assertTrue(self.payload["directed"])
        self.assertTrue(self.payload["multigraph"])
        self.assertEqual(self.payload["metadata"]["schema_version"], "1.1")
        self.assertEqual(
            self.payload["metadata"]["edge_direction"],
            "dependent_to_dependency",
        )

    def test_registers_structural_and_symbol_nodes(self) -> None:
        node_ids = {node["id"] for node in self.payload["nodes"]}
        expected = {
            "package:demo",
            "module:demo.core",
            "class:demo.core.Engine",
            "method:demo.core.Engine.run",
            "function:demo.helpers.helper",
            "variable:demo.core.Engine.value",
        }
        self.assertTrue(expected.issubset(node_ids))

    def test_resolves_imported_calls_and_class_relations(self) -> None:
        edges = self.payload["edges"]
        self.assertTrue(
            any(
                edge["source"] == "method:demo.core.Engine.run"
                and edge["target"] == "function:demo.helpers.helper"
                and edge["relation"] == "CALLS"
                for edge in edges
            )
        )
        relations = {edge["relation"] for edge in edges}
        for relation in (
            "CATCHES",
            "DECORATED_BY",
            "INHERITS_FROM",
            "PARAMETER_OF",
            "RAISES",
            "RETURNS",
        ):
            self.assertIn(relation, relations)

    def test_parallel_edge_keys_are_contiguous_per_ordered_pair(self) -> None:
        pairs: dict[tuple[str, str], list[int]] = {}
        for edge in self.payload["edges"]:
            pairs.setdefault((edge["source"], edge["target"]), []).append(edge["key"])
        for keys in pairs.values():
            self.assertEqual(sorted(keys), list(range(len(keys))))

    def test_analysis_is_deterministic(self) -> None:
        second = analyze_repository(FIXTURE).to_dict()
        self.assertEqual(self.payload, second)


if __name__ == "__main__":
    unittest.main()
