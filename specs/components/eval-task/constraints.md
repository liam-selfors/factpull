# Eval Task — Non-Functional Constraints

- **Standard library**, plus `duckdb`, besides its dependencies.
- Writes only under the output directory. Built databases are opened read-only.
- Scoring is deterministic: the same databases and keys give byte-identical `results.json` and `results.md`, apart from the `started_at` and `finished_at` values.
- No model is called by this component; only `build-task` calls one.
