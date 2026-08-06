# Graph ontology

The serialized object declares `directed: true` and `multigraph: true`.
Every edge points from the dependent or containing symbol to the dependency or
contained symbol.

## Nodes

| Kind | Meaning | Example ID |
|---|---|---|
| `project` | Repository as an analyzed artifact | `project:owner/repo` |
| `distribution` | Installable Python distribution boundary | `distribution:owner/repo` |
| `package` | Import/package directory | `package:src.example` |
| `file` | Physical Python source file | `file:src/example/core.py` |
| `module` | Importable module implemented by a file | `module:src.example.core` |
| `class` | Class definition | `class:src.example.core.Engine` |
| `function` | Function definition outside a class | `function:src.example.core.run` |
| `method` | Function definition directly inside a class | `method:src.example.core.Engine.run` |
| `variable` | Parameter, local, global, constant, import alias, or attribute | `variable:src.example.core.run.value` |
| `unresolved_symbol` | Referenced name whose target cannot be proven statically | `unresolved:client.send` |

## Edges

| Relation | Source → target |
|---|---|
| `CONTAINS` | Project/distribution/package → contained structure |
| `IMPLEMENTS` | File → module |
| `DECLARES` | Lexical scope → class, callable, or variable |
| `IMPORTS_MODULE` | Scope → imported module |
| `IMPORTS_SYMBOL` | Scope → imported symbol |
| `ALIASES` | Import variable → imported target |
| `INHERITS_FROM` | Class → base class |
| `DECORATED_BY` | Class or callable → decorator |
| `PARAMETER_OF` | Parameter variable → callable |
| `READS` | Scope → symbol read by an expression |
| `WRITES` | Scope → assigned variable or attribute |
| `CALLS` | Scope → called callable or unresolved target |
| `INSTANTIATES` | Scope → called target resolved as a class |
| `PASSES_AS_ARGUMENT` | Scope → symbol passed to a call |
| `ACCESSES_ATTRIBUTE` | Scope → attribute expression |
| `RETURNS` | Callable → returned symbol/expression |
| `RAISES` | Scope → raised exception |
| `CATCHES` | Scope → caught exception |

Parallel edges retain separate integer `key` values for each ordered
source/target pair. Source location attributes make repeated occurrences
distinguishable.

