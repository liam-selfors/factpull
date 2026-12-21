# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `export_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
DMT_ENV = "FACTPULL_DMT"
EXTENSIONS = {"mermaid": "mmd", "dbml": "dbml", "plantuml": "puml", "dot": "dot", "svg": "svg"}
```

`fp-config` (`find_workspace`, `load_config`, `ConfigError`) and
`dmt-runner` (`run_dmt`, `DmtNotFound`) are reached through dependency
loading with `repo_root`. The `dmt` command is
`os.environ["FACTPULL_DMT"]` when set, else `dmt`.

## Arguments

`argv` is `["export", WHAT, ...]`:

- `WHAT` `erd`, followed in any order by `--format FORMAT` (a key of
  `EXTENSIONS`; default `mermaid`), `--out FILE` and `--workspace DIR`.
- `WHAT` `dbt`, followed in any order by `--out DIR`, `--contracts` and
  `--workspace DIR`.

A missing or unknown `WHAT`, an unknown option, an option missing its
value, an option given twice, any other argument, or a format not in
`EXTENSIONS` prints exactly this line to stderr, nothing to stdout, and
returns 3:

`factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg] [--out FILE] [--workspace DIR] | factpull export dbt [--out DIR] [--contracts] [--workspace DIR]\n`

## Steps

1. Workspace: `find_workspace(DIR or the current directory)`, then
   `load_config`. A `ConfigError` prints `factpull: <message>` to
   stderr and returns 3.
2. Project: `config.output.project_dir`. When it has no file
   `dmt_project.yml`, print `factpull: no model at <project_dir>; run
   factpull build first` to stderr and return 3.
3. Output path: `--out` made absolute against the current directory;
   without `--out`, `<workspace>/exports/erd.<EXTENSIONS[format]>` for
   `erd` and `<workspace>/exports/dbt` for `dbt`. Parent directories
   are created (for `dbt`, the directory itself too).
4. dmt: `run_dmt(project_dir, args, dmt_command=<dmt command>)` with
   `args` `["erd", "export", "--format", FORMAT, "--out", <path>]` for
   `erd`, and `["dbt", "export", "--out", <path>, "--overwrite"]`,
   followed by `"--contracts"` when given, for `dbt`.
5. Result: when the result is `ok`, print `Wrote <path>` to stdout and
   return 0. Otherwise print `factpull: dmt <erd|dbt> export failed
   (exit <code>)`, then each of the result's diagnostics as `  <path>:<line>:
   <severity> <code>: <message>`, then, when there is no diagnostic, each
   non-empty line of dmt's stderr indented by two spaces, all to stderr,
   and return 1. `DmtNotFound` prints `factpull: <message>` to stderr and
   returns 3.

## Test fixtures

Tests make a workspace with a `factpull.toml`, a project directory with
an empty `dmt_project.yml`, and a fake `dmt`: an executable script in
`tmp_path`, named by `FACTPULL_DMT`, that appends its arguments, joined
by spaces, as one line to a log file, writes `diagram` to the path after
`--out` for `erd` (and creates that directory for `dbt`), and exits 0,
unless a criterion says otherwise.
