from __future__ import annotations

import unittest
from pathlib import Path

from pyrepo_multigraph.source import (
    AnalysisLimits,
    RepositoryValidationError,
    load_repository,
    parse_repository_input,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample_project"


class SourceTests(unittest.TestCase):
    def test_discovers_python_and_excludes_build_artifacts(self) -> None:
        bundle = load_repository(FIXTURE)
        self.assertEqual(bundle.python_file_count, 3)
        self.assertEqual(
            [source_file.path for source_file in bundle.files],
            ["demo/__init__.py", "demo/core.py", "demo/helpers.py"],
        )
        self.assertEqual(bundle.manifest_files, ["pyproject.toml"])
        self.assertFalse(bundle.truncated)

    def test_records_limit_truncation(self) -> None:
        bundle = load_repository(FIXTURE, limits=AnalysisLimits(max_files=1))
        self.assertEqual(len(bundle.files), 1)
        self.assertTrue(bundle.truncated)
        self.assertEqual(len(bundle.skipped_files), 2)

    def test_parses_supported_repository_inputs(self) -> None:
        github, clone_url = parse_repository_input("openai/tiktoken")
        self.assertEqual(github.slug, "openai/tiktoken")
        self.assertEqual(clone_url, "https://github.com/openai/tiktoken.git")

        gitlab, _ = parse_repository_input("https://gitlab.com/group/subgroup/repo")
        self.assertEqual(gitlab.owner, "group/subgroup")

    def test_rejects_credentials_in_remote_url(self) -> None:
        with self.assertRaises(RepositoryValidationError):
            parse_repository_input("https://user:token@github.com/owner/repo")


if __name__ == "__main__":
    unittest.main()
