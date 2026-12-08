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

Arguments are checked before anything else: an unknown option or extra
argument is a usage error even when no workspace can be found, and then
no file is read or written.

A `ConfigError` or `DiscoveryError` prints `factpull: <message>` to stderr
and returns 3. An unknown option or extra argument prints
`factpull: usage: factpull scan [--workspace DIR]` (or `factpull init [DIR]`)
to stderr and returns 3.
