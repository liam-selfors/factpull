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
   `erd`. For `dbt`, the `--out` given to dmt is instead a new empty
   temporary directory T (`tempfile.mkdtemp()`), with `args` `["dbt",
   "export", "--out", T]`, followed by `"--contracts"` when given; T is
   removed whatever happens next.
5. Result: when the result is not `ok`, print `factpull: dmt <erd|dbt>
   export failed (exit <code>)`, then each of the result's diagnostics as
   `  <path>:<line>: <severity> <code>: <message>`, then, when there is no
   diagnostic, each non-empty line of dmt's stderr indented by two
   spaces, all to stderr, and return 1. `DmtNotFound` prints `factpull:
   <message>` to stderr and returns 3. For `erd`, when it is `ok`, print
   `Wrote <path>` to stdout and return 0. For `dbt`, continue with "dbt
   files".

## dbt files

The export changes only the files it wrote itself. It knows them from its
*manifest*, `<out>/.factpull-dbt.json`, a JSON object `{"files": {<path>:
<sha256>}}`: each file it wrote at the last export, by its path relative
to `<out>` with `/` separators, and the lowercase hex SHA-256 of the
bytes it wrote. A manifest that is not such an object counts as empty.
A missing manifest counts as empty too, except in the default folder
`<workspace>/exports/dbt` (no `--out`), which earlier versions wrote
without a manifest: there, *upgrade mode* applies, as the steps below
state, so the first export after upgrading replaces the files it writes,
as `--overwrite` did, and deletes nothing. A manifest path that is absolute, has an empty, `.` or `..`
part, or contains `\` is ignored, so the export never reaches outside
`<out>`.

A file under `<out>` is *Factpull's* when its path is in the manifest and
its current SHA-256 equals the recorded one. A file Factpull wrote and a
person then changed is not Factpull's any more.

1. *New files*: every file under T, by path relative to T.
2. *Conflicts*: none in upgrade mode. Otherwise, new files whose path under `<out>` already exists and is
   not Factpull's. When there is any, print `factpull: not replacing
   files in <out> that Factpull did not write or that changed since:
   <paths>` (sorted, joined by `, `) to stderr, change nothing under
   `<out>`, and return 3.
3. Copy each new file to `<out>`, creating directories, replacing the
   file there.
4. In upgrade mode, delete nothing; each existing file under `<out>`
   that is not a new file is *not removed*. Otherwise, each path in the
   manifest that is not a new file: when the file is
   Factpull's, delete it, then delete each directory above it, up to but
   not including `<out>`, that is now empty; when it exists but is not
   Factpull's, keep it.
5. Write the manifest of the new files, with the SHA-256 of each as
   copied, keys sorted, `indent=2`, and a final newline.
6. Print to stdout, in this order: `Wrote <out>`; `Kept <path>: changed
   since Factpull wrote it` for each file step 4 kept, sorted by path;
   `Not removed <path>: no manifest yet to tell whether Factpull wrote it` for
   each file step 4 found not removed, sorted by path; and, when step 4 deleted any file, `Removed <n> file(s) no longer
   exported: <paths>` (sorted, joined by `, `). Return 0.

## Test fixtures

Tests make a workspace with a `factpull.toml`, a project directory with
an empty `dmt_project.yml`, and a fake `dmt`: an executable script in
`tmp_path`, named by `FACTPULL_DMT`, that appends its arguments, joined
by spaces, as one line to a log file, writes `diagram` to the path after
`--out` for `erd` (and creates that directory for `dbt`), and exits 0,
unless a criterion says otherwise. For `dbt` it writes each path of the
environment variable `FAKE_DBT_FILES` (relative paths joined by `,`;
default `sources/main.yml`) under the directory after `--out`, holding
`generated <path>\n`.
