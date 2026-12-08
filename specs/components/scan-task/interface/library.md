# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `scan_task.py`.

```
main(argv: list[str], *, repo_root: str = ".") -> int
STATE_FILE = ".factpull/state.json"
```

`argv[0]` is the verb (`init` or `scan`). Dependencies: `fp-config`
(`find_workspace`, `load_config`, `default_config_text`, `ConfigError`)
and `source-discovery` (`discover`, `compare`, `DiscoveryError`), through
dependency loading with `repo_root`.

## `factpull init [DIR]`

`DIR` defaults to the current directory and is created if missing. When
`DIR/factpull.toml` exists, print `factpull: factpull.toml already exists
in <DIR>` to stderr and return 3. Otherwise write `default_config_text()`
to `DIR/factpull.toml`, create `DIR/sources/`, print
`Created <DIR>/factpull.toml`, and return 0.

## `factpull scan [--workspace DIR]`

The workspace is `find_workspace(DIR or the current directory)`. Load
the config, `discover(config.sources.paths, config.sources.exclude,
workspace)`, and `compare` with `<workspace>/.factpull/state.json`. Print
one line per source, sorted by source id, `<status> <kind> <source id>`
with status `new`, `changed` or `unchanged`, then one line `removed -
<source id>` per removed id, then
`<n> new, <n> changed, <n> unchanged, <n> removed`. Return 0.

## Errors

Arguments are checked before anything else: an unknown option, an
option missing its value, or an extra argument is a usage error even
when no workspace can be found, and then no file or directory is read,
created or written. `init` takes at most one argument, which must not
start with `-`; `scan` takes only `--workspace DIR`.

A `ConfigError` or `DiscoveryError` prints exactly
`factpull: <message>\n` to stderr, where `<message>` is `str()` of the
error, and returns 3. A usage error prints exactly
`factpull: usage: factpull scan [--workspace DIR]\n` (or
`factpull: usage: factpull init [DIR]\n` for `init`) to stderr, prints
nothing to stdout, and returns 3.

## Dependency loading

Each dependency is loaded by file path every time a function needs it,
never by a bare `import` and never cached outside `sys.modules`. The
file is `<repo_root>/gen/<slug>/<module>.py` when `<repo_root>/gen/<slug>/`
exists, otherwise the same path under the tool root: the parent of the
`gen` directory that holds this component's own module file. When
`sys.modules[<module>]` already holds a module whose `__file__` resolves
to that same file, it is used as is; otherwise the file is executed and
the new module is stored as `sys.modules[<module>]`.
