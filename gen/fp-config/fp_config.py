"""Factpull configuration: find a workspace and read its factpull.toml."""

import os
import re
import tomllib
import urllib.parse
from dataclasses import dataclass


class ConfigError(ValueError):
    pass


@dataclass(eq=True)
class SourcesConfig:
    paths: list
    exclude: list


@dataclass(eq=True)
class Connection:
    name: str
    url: str
    schemas: list


@dataclass(eq=True)
class ModelConfig:
    provider: str
    extract_model: str
    schema_model: str
    api_key_env: str


@dataclass(eq=True)
class ExtractConfig:
    chunk_chars: int
    overlap_chars: int
    min_confidence: float


@dataclass(eq=True)
class OutputConfig:
    project_dir: str
    target: str
    duckdb_path: str
    postgres_url: str


@dataclass(eq=True)
class Config:
    workspace: str
    sources: SourcesConfig
    connections: list
    model: ModelConfig
    extract: ExtractConfig
    output: OutputConfig


_FILE = "factpull.toml"

_KEYS = {
    "sources": ("paths", "exclude"),
    "connections": ("name", "url", "schemas"),
    "model": ("provider", "extract_model", "schema_model", "api_key_env"),
    "extract": ("chunk_chars", "overlap_chars", "min_confidence"),
    "output": ("project_dir", "target", "duckdb_path", "postgres_url"),
}

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_VAR_RE = re.compile(r"\$\{([^}]*)\}")
_URL_SCHEMES = ("duckdb", "sqlite", "postgresql")
_PROVIDERS = ("anthropic", "none")
_TARGETS = ("duckdb", "postgres")


def _is_str(v):
    return isinstance(v, str)


def _is_str_list(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _get(tbl, prefix, key, default, check, what):
    value = tbl.get(key, default)
    if not check(value):
        raise ConfigError(f"{prefix}.{key}: expected {what}")
    return value


def _check_keys(tbl, prefix, table_name):
    for key in tbl:
        if key not in _KEYS[table_name]:
            raise ConfigError(f"{prefix}.{key}: unknown key")


def _table(data, name):
    tbl = data.get(name, {})
    if not isinstance(tbl, dict):
        raise ConfigError(f"{name}: expected a table")
    _check_keys(tbl, name, name)
    return tbl


def _expand(value, key, environ):
    for var in _VAR_RE.findall(value):
        if var not in environ:
            raise ConfigError(
                f"{key}: environment variable {var} is not set")
    return _VAR_RE.sub(lambda m: environ[m.group(1)], value)


def _resolve(workspace, path):
    return os.path.abspath(os.path.join(workspace, path))


def find_workspace(start: str) -> str:
    directory = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(directory, _FILE)):
            return directory
        parent = os.path.dirname(directory)
        if parent == directory:
            raise ConfigError(
                f"{_FILE}: no workspace found at or above {start}")
        directory = parent


def _connections(data, environ):
    items = data.get("connections", [])
    if not isinstance(items, list):
        raise ConfigError("connections: expected an array of tables")
    result = []
    seen = set()
    for i, item in enumerate(items):
        prefix = f"connections[{i}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{prefix}: expected a table")
        _check_keys(item, prefix, "connections")
        if "name" not in item:
            raise ConfigError(f"{prefix}.name: missing")
        name = _get(item, prefix, "name", None, _is_str, "a string")
        if not _NAME_RE.match(name):
            raise ConfigError(
                f"{prefix}.name: {name!r} does not match ^[a-z][a-z0-9_]*$")
        if name in seen:
            raise ConfigError(f"{prefix}.name: duplicate name {name!r}")
        seen.add(name)
        if "url" not in item:
            raise ConfigError(f"{prefix}.url: missing")
        url = _get(item, prefix, "url", None, _is_str, "a string")
        url = _expand(url, f"{prefix}.url", environ)
        scheme = urllib.parse.urlsplit(url).scheme
        if scheme not in _URL_SCHEMES:
            raise ConfigError(
                f"{prefix}.url: scheme must be duckdb, sqlite or postgresql")
        schemas = _get(item, prefix, "schemas", [], _is_str_list,
                       "a list of strings")
        result.append(Connection(name=name, url=url, schemas=list(schemas)))
    return result


def load_config(workspace: str, environ: dict | None = None) -> Config:
    if environ is None:
        environ = os.environ
    workspace = os.path.abspath(workspace)
    path = os.path.join(workspace, _FILE)
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{_FILE}: not found in {workspace}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{_FILE}: invalid TOML: {exc}") from None

    for name in data:
        if name not in _KEYS:
            raise ConfigError(f"{name}: unknown key")

    src = _table(data, "sources")
    paths = _get(src, "sources", "paths", ["sources"], _is_str_list,
                 "a list of strings")
    exclude = _get(src, "sources", "exclude", [], _is_str_list,
                   "a list of strings")
    sources = SourcesConfig(
        paths=[_resolve(workspace, p) for p in paths],
        exclude=list(exclude),
    )

    connections = _connections(data, environ)

    mdl = _table(data, "model")
    provider = _get(mdl, "model", "provider", "anthropic", _is_str,
                    "a string")
    if provider not in _PROVIDERS:
        raise ConfigError("model.provider: must be 'anthropic' or 'none'")
    model = ModelConfig(
        provider=provider,
        extract_model=_get(mdl, "model", "extract_model",
                           "claude-sonnet-5-5", _is_str, "a string"),
        schema_model=_get(mdl, "model", "schema_model",
                          "claude-opus-5-5", _is_str, "a string"),
        api_key_env=_get(mdl, "model", "api_key_env",
                         "ANTHROPIC_API_KEY", _is_str, "a string"),
    )

    ext = _table(data, "extract")
    chunk = _get(ext, "extract", "chunk_chars", 6000, _is_int,
                 "an integer")
    if chunk < 500:
        raise ConfigError("extract.chunk_chars: must be at least 500")
    overlap = _get(ext, "extract", "overlap_chars", 400, _is_int,
                   "an integer")
    if overlap < 0 or overlap >= chunk:
        raise ConfigError(
            "extract.overlap_chars: must be >= 0 and below chunk_chars")
    conf = _get(ext, "extract", "min_confidence", 0.5, _is_number,
                "a number")
    if conf < 0 or conf > 1:
        raise ConfigError("extract.min_confidence: must be in [0, 1]")
    extract = ExtractConfig(chunk_chars=chunk, overlap_chars=overlap,
                            min_confidence=float(conf))

    out = _table(data, "output")
    project_dir = _get(out, "output", "project_dir", "model", _is_str,
                       "a string")
    target = _get(out, "output", "target", "duckdb", _is_str, "a string")
    if target not in _TARGETS:
        raise ConfigError("output.target: must be 'duckdb' or 'postgres'")
    duckdb_path = _get(out, "output", "duckdb_path", "factpull.duckdb",
                       _is_str, "a string")
    postgres_url = _get(out, "output", "postgres_url", "", _is_str,
                        "a string")
    postgres_url = _expand(postgres_url, "output.postgres_url", environ)
    if target == "postgres" and postgres_url == "":
        raise ConfigError(
            "output.postgres_url: required when output.target is postgres")
    output = OutputConfig(
        project_dir=_resolve(workspace, project_dir),
        target=target,
        duckdb_path=_resolve(workspace, duckdb_path),
        postgres_url=postgres_url,
    )

    return Config(
        workspace=workspace,
        sources=sources,
        connections=connections,
        model=model,
        extract=extract,
        output=output,
    )


_DEFAULT_TEXT = """\
# Sources: directories or files to read, relative to the workspace or absolute,
# and glob patterns of source ids to skip.
[sources]
paths = ["sources"]
exclude = []

# Database connections: add one [[connections]] table per database, e.g.
# [[connections]]
# name = "crm"
# url = "postgresql://user:${CRM_PASSWORD}@host/db"
# schemas = []

# Model: provider is "anthropic" or "none"; the API key is read from api_key_env.
[model]
provider = "anthropic"
extract_model = "claude-sonnet-5-5"
schema_model = "claude-opus-5-5"
api_key_env = "ANTHROPIC_API_KEY"

# Extraction: chunk size and overlap in characters, minimum fact confidence.
[extract]
chunk_chars = 6000
overlap_chars = 400
min_confidence = 0.5

# Output: dmt project directory and load target ("duckdb" or "postgres").
[output]
project_dir = "model"
target = "duckdb"
duckdb_path = "factpull.duckdb"
postgres_url = ""
"""


def default_config_text() -> str:
    return _DEFAULT_TEXT
