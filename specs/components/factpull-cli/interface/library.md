# Library

One module file, `factpull_cli.py`.

```
main(argv: list[str], *, tool_root: str | None = None) -> int
verbs() -> list[tuple[str, str, str]]
VERSION = "0.1.0a3"
```

`verbs()` returns `(verb, component slug, description)` tuples in this
order:

| Verb | Component | Description |
| --- | --- | --- |
| init | scan-task | Create factpull.toml and a sources folder |
| scan | scan-task | List sources and what changed since the last build |
| build | build-task | Read sources, build the model, deploy and load it |
| query | query-task | Run a SQL query against the built database |
| discrepancies | discrepancy-task | List open discrepancies with their evidence |
| resolve | discrepancy-task | Record a decision about a discrepancy |
| report | report-task | Decisions this week and open action items |
| review | report-task | List claims stated with low confidence |
| history | report-task | Show every value an entity's claims have had |
| eval | eval-task | Score extraction and disagreements against answer keys |
| export | export-task | Export the model as an ERD or dbt YAML through dmt |

`tool_root` defaults to the parent of the nearest directory named `gen`
above this module's own file.

## Routing

For `argv[0]` a verb above, `main` loads the component's module from
`<tool_root>/gen/<slug>/<module>.py`, where `<module>` is the slug with
`-` replaced by `_`, and returns `int(<module>.main(argv, repo_root=<tool_root>) or 0)`,
passing `argv` unchanged, verb included.

## Usage, version and errors

- `--version` or `-V`: print `factpull 0.1.0a3`, return 0.
- no arguments, `help`, `--help` or `-h`: print `usage: factpull <verb> [args]`
  then one line per verb, `  <verb padded to 8> <description>`, return 0.
- any other first argument: print `factpull: unknown verb <x>` and then
  the usage line to stderr, return 3.
- a module that cannot be loaded: print
  `factpull: cannot load <slug>: <reason>` to stderr, return 3; when the
  file does not exist, `<reason>` is `no module <module> in <tool_root>/gen/<slug>`.
