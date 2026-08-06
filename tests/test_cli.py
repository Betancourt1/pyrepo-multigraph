from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pyrepo_multigraph.cli import main

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project"


class CliTests(unittest.TestCase):
    def test_build_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory) / "graph.json"
            self.assertEqual(main(["build", str(FIXTURE), "-o", str(output)]), 0)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertGreater(payload["summary"]["nodes"], 0)
            self.assertEqual(main(["validate", str(output)]), 0)


if __name__ == "__main__":
    unittest.main()
