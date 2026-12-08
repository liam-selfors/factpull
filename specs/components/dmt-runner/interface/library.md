# Library

One module file, `dmt_runner.py`.

```
run_dmt(project_dir: str, args: list[str], *, dmt_command: str = "dmt", env: dict | None = None, timeout: float = 600) -> DmtResult
parse_diagnostics(text: str) -> list[Diagnostic]
parse_test_summary(text: str) -> TestSummary | None
build(project_dir: str, *, dmt_command: str = "dmt", env: dict | None = None) -> list[DmtResult]
class DmtNotFound(Exception)
```

`DmtResult`, `Diagnostic` and `TestSummary` are dataclasses (`eq=True`)
with the fields of their data documents, built by keyword.

## Running

`run_dmt` runs `[dmt_command, *args]` with working directory
`project_dir`, the current environment updated with `env`, stdout and
stderr captured as UTF-8 text (invalid bytes replaced), and the given
timeout. When `dmt_command` cannot be started (not found or not
executable), it raises `DmtNotFound` whose message contains
`dmt_command`. When the timeout passes, the process is killed and the
result has `exit_code` `-1`, `timed_out` `True`, and whatever output was
captured (empty strings when none).

`ok` is `exit_code == 0`. `diagnostics` is `parse_diagnostics(stdout + "\n" + stderr)`.
`tests` is `parse_test_summary(stdout)`.

## dmt's output

dmt prints each compile diagnostic on its own line as
`<path>:<line>: <severity> <code>: <message>`, where `<path>` and
`<line>` may each be `None`, `<severity>` is `error` or `warning`, and
`<code>` contains no spaces. `parse_diagnostics` returns one
`Diagnostic` per such line, in order, with `path` and `line` set to
`None` when printed as `None`; `line` is an `int` otherwise. Lines that
do not match are ignored.

`dmt test` ends with `Tests: <p> passed, <f> failed, <e> errored`.
`parse_test_summary` returns the last such line's counts, or `None` when
there is none. A test line is `PASS <name>`, `FAIL <name> (<n> violating
rows)` or `ERROR <name>: <message>`; the names of `FAIL` and `ERROR`
lines, in order, go into `failed` and `errored`.

dmt's exit codes: `0` success; `1` a failure was found; `2` refused by
policy; `3` usage or configuration error; `4` connection error.

## Build sequence

`build` runs, in order, `compile`, `plan`, `apply`, `test`, stopping
after the first result whose `ok` is false, and returns the results run.
