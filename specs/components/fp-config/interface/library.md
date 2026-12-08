# Library

One module file, `fp_config.py`.

```
find_workspace(start: str) -> str
load_config(workspace: str, environ: dict | None = None) -> Config
default_config_text() -> str
class ConfigError(ValueError)
```

`Config` and its parts are dataclasses (`eq=True`) with the fields of
`interface/data/Config.md`, in that order, built by keyword.

`environ` defaults to `os.environ` and is the only place `${VAR}` values
are read from.

## The file

`factpull.toml` lives in the workspace root. Every table and key is
optional; this is the whole format, with each key's default:

```toml
[sources]
paths = ["sources"]          # list of str, relative to the workspace or absolute
exclude = []                 # list of str, glob patterns matched against source ids

[[connections]]              # zero or more
name = "crm"                 # str, required, unique, matches ^[a-z][a-z0-9_]*$
url = "duckdb:///abs/path.duckdb"   # str, required; scheme duckdb, sqlite or postgresql
schemas = []                 # list of str; empty means every schema

[model]
provider = "anthropic"       # "anthropic" or "none"
extract_model = "claude-sonnet-5-5"
schema_model = "claude-opus-5-5"
api_key_env = "ANTHROPIC_API_KEY"

[extract]
chunk_chars = 6000           # int, >= 500
overlap_chars = 400          # int, >= 0 and < chunk_chars
min_confidence = 0.5         # float, 0 <= x <= 1

[output]
project_dir = "model"        # str, relative to the workspace or absolute
target = "duckdb"            # "duckdb" or "postgres"
duckdb_path = "factpull.duckdb"     # str, relative to the workspace or absolute
postgres_url = ""            # str; required (non-empty) when target is "postgres"
```

The fields resolved against the workspace are exactly `sources.paths`,
`output.project_dir` and `output.duckdb_path`. `Config.workspace` is
`os.path.abspath` of the `workspace` argument; each relative value `v` is
stored as `os.path.join(Config.workspace, v)`, and an absolute value is
stored unchanged. Symlinks are not resolved. In a connection `url`, each `${NAME}` is replaced by
`environ[NAME]`; so is each `${NAME}` in `output.postgres_url`.

## Errors

Every error is a `ConfigError` whose message starts with the dotted key it
is about (for example `extract.overlap_chars: `), or with `factpull.toml: `
for an error about the file as a whole. For a key inside a connection the
key is written `connections[<i>].<key>` with a 0-based index.
