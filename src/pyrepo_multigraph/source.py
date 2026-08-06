"""Repository materialization, validation, and bounded source discovery."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import tokenize
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_MAX_FILES = 36
DEFAULT_MAX_FILE_BYTES = 200_000
DEFAULT_MAX_TOTAL_BYTES = 1_500_000

IGNORED_PATH_PARTS = frozenset(
    {
        ".git",
        ".hg",
        ".mypy_cache",
        ".nox",
        ".pytest_cache",
        ".ruff_cache",
        ".svn",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "htmlcov",
        "node_modules",
        "site-packages",
        "vendor",
        "venv",
    }
)

PYTHON_MANIFESTS = frozenset(
    {
        "pdm.lock",
        "pipfile",
        "poetry.lock",
        "pyproject.toml",
        "requirements-dev.txt",
        "requirements.txt",
        "setup.cfg",
        "setup.py",
        "tox.ini",
    }
)


class RepositoryValidationError(ValueError):
    """Raised when a source cannot be treated as a safe Python repository."""


@dataclass(frozen=True, slots=True)
class AnalysisLimits:
    max_files: int | None = DEFAULT_MAX_FILES
    max_file_bytes: int | None = DEFAULT_MAX_FILE_BYTES
    max_total_bytes: int | None = DEFAULT_MAX_TOTAL_BYTES

    def __post_init__(self) -> None:
        for field_name in ("max_files", "max_file_bytes", "max_total_bytes"):
            value = getattr(self, field_name)
            if value is not None and value < 1:
                raise ValueError(f"{field_name} must be positive or None")


@dataclass(frozen=True, slots=True)
class RepositoryIdentity:
    provider: str
    owner: str
    name: str
    slug: str
    canonical_url: str


@dataclass(frozen=True, slots=True)
class PythonSourceFile:
    path: str
    content: str
    size: int


@dataclass(slots=True)
class RepositoryBundle:
    identity: RepositoryIdentity
    source: str
    default_branch: str
    commit_sha: str
    commit_datetime: str
    remote_url: str | None
    python_file_count: int
    manifest_files: list[str]
    files: list[PythonSourceFile]
    truncated: bool
    skipped_files: list[dict[str, str | int]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _MaterializedRepository:
    root: Path
    identity: RepositoryIdentity
    source: str


def load_repository(
    source: str | os.PathLike[str],
    *,
    ref: str | None = None,
    limits: AnalysisLimits | None = None,
) -> RepositoryBundle:
    """Load a local directory or shallow-clone a public GitHub/GitLab repository."""
    effective_limits = limits or AnalysisLimits()
    with _materialize_repository(source, ref=ref) as materialized:
        return _build_bundle(materialized, effective_limits)


@contextmanager
def _materialize_repository(
    source: str | os.PathLike[str], *, ref: str | None
) -> Iterator[_MaterializedRepository]:
    raw_source = os.fspath(source).strip()
    if not raw_source:
        raise RepositoryValidationError("Repository source cannot be empty.")

    local_path = Path(raw_source).expanduser()
    if local_path.exists():
        if not local_path.is_dir():
            raise RepositoryValidationError(
                "Local repository source must be a directory."
            )
        root = local_path.resolve()
        yield _MaterializedRepository(
            root=root,
            identity=_identity_for_local(root),
            source=str(root),
        )
        return

    identity, clone_url = parse_repository_input(raw_source)
    temp_root = Path(tempfile.mkdtemp(prefix="pyrepo-multigraph-"))
    checkout = temp_root / "repository"
    args = ["git", "clone", "--depth", "1", "--single-branch", "--quiet"]
    if ref:
        args.extend(["--branch", ref])
    args.extend([clone_url, str(checkout)])
    try:
        _run(args, timeout=120)
        yield _MaterializedRepository(
            root=checkout,
            identity=identity,
            source=identity.canonical_url,
        )
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "git clone failed").strip()
        raise RepositoryValidationError(
            f"Could not clone the public repository: {detail}"
        ) from error
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def parse_repository_input(raw_input: str) -> tuple[RepositoryIdentity, str]:
    """Normalize a public GitHub/GitLab root URL or an owner/repository slug."""
    value = raw_input.strip()
    slug_match = re.fullmatch(r"([\w.-]+)/([\w.-]+?)(?:\.git)?", value)
    if slug_match:
        owner, name = slug_match.groups()
        identity = RepositoryIdentity(
            provider="github",
            owner=owner,
            name=name,
            slug=f"{owner}/{name}",
            canonical_url=f"https://github.com/{owner}/{name}",
        )
        return identity, f"{identity.canonical_url}.git"

    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname not in {"github.com", "gitlab.com"}:
        raise RepositoryValidationError(
            "Use a local directory or a public HTTPS GitHub/GitLab repository URL."
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RepositoryValidationError(
            "Repository URLs cannot contain credentials, query strings, or fragments."
        )

    parts = [
        part for part in parsed.path.strip("/").removesuffix(".git").split("/") if part
    ]
    if parsed.hostname == "github.com":
        if len(parts) != 2:
            raise RepositoryValidationError("Use the root URL of a GitHub repository.")
        owner, name = parts
        provider = "github"
    else:
        if "-" in parts:
            parts = parts[: parts.index("-")]
        if len(parts) < 2:
            raise RepositoryValidationError("Use the root URL of a GitLab repository.")
        owner, name = "/".join(parts[:-1]), parts[-1]
        provider = "gitlab"

    slug = f"{owner}/{name}"
    canonical_url = f"https://{parsed.hostname}/{slug}"
    return (
        RepositoryIdentity(
            provider=provider,
            owner=owner,
            name=name,
            slug=slug,
            canonical_url=canonical_url,
        ),
        f"{canonical_url}.git",
    )


def _identity_for_local(root: Path) -> RepositoryIdentity:
    remote_url = _git_value(root, "remote", "get-url", "origin")
    if remote_url:
        try:
            normalized = _normalize_git_remote(remote_url)
            return parse_repository_input(normalized)[0]
        except RepositoryValidationError:
            pass
    name = root.name
    return RepositoryIdentity(
        provider="local",
        owner=root.parent.name,
        name=name,
        slug=name,
        canonical_url=root.as_uri(),
    )


def _normalize_git_remote(remote: str) -> str:
    value = remote.strip()
    scp_match = re.fullmatch(r"git@([^:]+):(.+)", value)
    if scp_match:
        host, path = scp_match.groups()
        return f"https://{host}/{path.removesuffix('.git')}"
    parsed = urlparse(value)
    if parsed.scheme in {"http", "https", "ssh"} and parsed.hostname:
        return (
            f"https://{parsed.hostname}/{parsed.path.strip('/').removesuffix('.git')}"
        )
    return value


def _build_bundle(
    materialized: _MaterializedRepository, limits: AnalysisLimits
) -> RepositoryBundle:
    root = materialized.root
    python_paths, manifests = _discover_paths(root)
    if not python_paths:
        raise RepositoryValidationError("The repository contains no Python files.")

    selected_paths = sorted(python_paths, key=lambda path: (_file_priority(path), path))
    truncated = False
    skipped: list[dict[str, str | int]] = []
    if limits.max_files is not None and len(selected_paths) > limits.max_files:
        for path in selected_paths[limits.max_files :]:
            skipped.append({"path": path, "reason": "max_files"})
        selected_paths = selected_paths[: limits.max_files]
        truncated = True

    files: list[PythonSourceFile] = []
    total_bytes = 0
    for relative_path in selected_paths:
        full_path = root / Path(relative_path)
        size = full_path.stat().st_size
        if limits.max_file_bytes is not None and size > limits.max_file_bytes:
            skipped.append(
                {"path": relative_path, "reason": "max_file_bytes", "size": size}
            )
            truncated = True
            continue
        if (
            limits.max_total_bytes is not None
            and total_bytes + size > limits.max_total_bytes
        ):
            skipped.append(
                {"path": relative_path, "reason": "max_total_bytes", "size": size}
            )
            truncated = True
            continue
        try:
            with tokenize.open(full_path) as source_file:
                content = source_file.read()
        except (LookupError, OSError, SyntaxError, UnicodeError) as error:
            skipped.append(
                {
                    "path": relative_path,
                    "reason": f"decode_error:{type(error).__name__}",
                }
            )
            truncated = True
            continue
        files.append(PythonSourceFile(path=relative_path, content=content, size=size))
        total_bytes += size

    if not files:
        raise RepositoryValidationError(
            "Python files were found, but none fit the configured analysis limits."
        )

    return RepositoryBundle(
        identity=materialized.identity,
        source=materialized.source,
        default_branch=_git_value(root, "branch", "--show-current") or "",
        commit_sha=_git_value(root, "rev-parse", "HEAD") or "",
        commit_datetime=_git_value(root, "show", "-s", "--format=%cI", "HEAD") or "",
        remote_url=_git_value(root, "remote", "get-url", "origin"),
        python_file_count=len(python_paths),
        manifest_files=manifests,
        files=files,
        truncated=truncated,
        skipped_files=skipped,
    )


def _discover_paths(root: Path) -> tuple[list[str], list[str]]:
    python_paths: list[str] = []
    manifests: list[str] = []
    for current_root, directories, filenames in os.walk(root, followlinks=False):
        directories[:] = sorted(
            directory
            for directory in directories
            if directory.lower() not in IGNORED_PATH_PARTS
            and not (Path(current_root) / directory).is_symlink()
        )
        current = Path(current_root)
        for filename in sorted(filenames):
            full_path = current / filename
            if full_path.is_symlink():
                continue
            relative_path = full_path.relative_to(root).as_posix()
            lower_name = filename.lower()
            if lower_name in PYTHON_MANIFESTS or (
                lower_name.startswith("requirements-") and lower_name.endswith(".txt")
            ):
                manifests.append(relative_path)
            if lower_name.endswith(".py"):
                python_paths.append(relative_path)
    return sorted(python_paths), sorted(manifests)


def _file_priority(path: str) -> int:
    lower = path.lower()
    if lower.startswith(("src/", "lib/")) or "/src/" in lower or "/lib/" in lower:
        return 0
    if re.search(r"(^|/)(__init__|main|app|core|models|views|utils)\.py$", lower):
        return 1
    if lower.startswith(("test", "example")) or "/test" in lower or "/example" in lower:
        return 4
    if lower.startswith("docs/") or "/docs/" in lower:
        return 5
    return 2


def _git_value(root: Path, *args: str) -> str | None:
    try:
        result = _run(
            ["git", "-C", str(root), *args],
            timeout=10,
            check=True,
        )
    except (
        FileNotFoundError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
    ):
        return None
    return result.stdout.strip() or None


def _run(
    args: list[str], *, timeout: int, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        check=check,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
