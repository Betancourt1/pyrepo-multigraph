# pyrepo-multigraph

`pyrepo-multigraph` ingests a local Python project or a public GitHub/GitLab
repository, parses its source with Python's built-in AST, and emits a directed
multigraph as JSON. The output schema is the one consumed by
[Python Graph Study](https://www.aicode.fbetancourt.work).

The graph is intentionally a multigraph: two symbols can be connected by
several occurrences and several relation types. Edge direction is always
`dependent_to_dependency`; for example, a function that calls another function
is the source of a `CALLS` edge.

## Install

```bash
python -m pip install -e .
```

The core has no runtime dependencies. Python 3.11 or newer and `git` are enough.
NetworkX support is optional:

```bash
python -m pip install -e '.[networkx]'
```

## Use

Analyze a local checkout:

```bash
pyrepo-multigraph build ./my-project --output my-project.multigraph.json
```

Analyze a public repository without keeping a clone:

```bash
pyrepo-multigraph build openai/tiktoken --output tiktoken.multigraph.json
pyrepo-multigraph build https://gitlab.com/group/project --ref main -o graph.json
```

Inspect the schema contract or a generated graph:

```bash
pyrepo-multigraph ontology
pyrepo-multigraph validate graph.json
pyrepo-multigraph stats graph.json
```

By default the ingestor uses the same safety envelope as the site: at most 36
selected `.py` files, 200 KB per file, and 1.5 MB of Python source in total.
Selection prioritizes `src/`, `lib/`, package entry points, and core modules;
tests, examples, and docs come later. Use `--max-files 0`,
`--max-file-bytes 0`, or `--max-total-bytes 0` to disable an individual limit.
The output metadata records whether any limit caused truncation.

## Python API

```python
from pyrepo_multigraph import AnalysisLimits, analyze_repository

graph = analyze_repository(
    "./my-project",
    limits=AnalysisLimits(max_files=None),
)

payload = graph.to_dict()
print(payload["summary"])

# Optional: pip install 'pyrepo-multigraph[networkx]'
multidigraph = graph.to_networkx()
```

## Ontology

The stable node kinds are `project`, `distribution`, `package`, `module`,
`file`, `class`, `function`, `method`, `variable`, and `unresolved_symbol`.
The stable edge relations are documented in [docs/ontology.md](docs/ontology.md).

Unresolved symbols are data, not parser failures. Static analysis cannot know
the runtime target of every dynamic import, monkey patch, descriptor, or
polymorphic call. Keeping those references visible is useful for comparing
repository structure, provided they are not mistaken for proven defects.

## Reproducibility and limits

- The graph records the analyzed commit when the source is a Git checkout.
- Nodes and edges are sorted for deterministic JSON output.
- Syntax errors are isolated per file and reported in metadata.
- Generated, vendored, virtual-environment, cache, and build directories are
  excluded before file selection.
- This is syntactic static analysis, not a Python runtime or type checker.

Run the test suite with:

```bash
python -m unittest discover -s tests -v
```

## License

MIT.

