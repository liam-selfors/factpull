"""Factpull configuration: locate a workspace and load its factpull.toml."""

import os
import re
import tomllib
from dataclasses import dataclass, field
from urllib.parse import urlsplit

FILE_NAME = "factpull.toml"


class ConfigError(ValueError):
    pass


@dataclass(eq=True)
class SourcesConfig:
    paths: list = field(default_factory=list)
    exclude: list = field(default_factory=list)


@dataclass(eq=True)
class Connection:
    name: str = ""
    url: str = ""
    schemas: list = field(default_factory=list)


@dataclass(eq=True)
class ModelConfig:
    provider: str = "anthropic"
    extract_model: str = "claude-sonnet-5-5"
    schema_model: str = "claude-opus-5-5"
    api_key_env: str = "ANTHROPIC_API_KEY"


@dataclass(eq=True)
class ExtractConfig:
    chunk_chars: int = 6000
    overlap_chars: int = 400
    min_confidence: float = 0.5
    passes: int = 2


@dataclass(eq=True)
class OutputConfig:
    project_dir: str = "model"
    target: str = "duckdb"
    duckdb_path: str = "factpull.duckdb"
    postgres_url: str = ""


@dataclass(eq=True)
class Config:
    workspace: str
    sources: SourcesConfig
    connections: list
    model: ModelConfig
    extract: ExtractConfig
    output: OutputConfig


def _is_str(v):
    return isinstance(v, str)


def _is_int(v):
    return type(v) is int


def _is_float(v):
    return type(v) in (int, float)


def _is_list_str(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


_TYPE_NAMES = {
    _is_str: "a string",
    _is_int: "an integer",
    _is_float: "a number",
    _is_list_str: "a list of strings",
}

_FORMAT = {
    "sources": {
        "paths": (["sources"], _is_list_str),
        "exclude": ([], _is_list_str),
    },
    "model": {
        "provider": ("anthropic", _is_str),
        "extract_model": ("claude-sonnet-5-5", _is_str),
        "schema_model": ("claude-opus-5-5", _is_str),
        "api_key_env": ("ANTHROPIC_API_KEY", _is_str),
    },
    "extract": {
        "chunk_chars": (6000, _is_int),
        "overlap_chars": (400, _is_int),
        "min_confidence": (0.5, _is_float),
        "passes": (2, _is_int),
    },
    "output": {
        "project_dir": ("model", _is_str),
        "target": ("duckdb", _is_str),
        "duckdb_path": ("factpull.duckdb", _is_str),
        "postgres_url": ("", _is_str),
    },
}

_CONNECTION_FORMAT = {
    "name": _is_str,
    "url": _is_str,
    "schemas": _is_list_str,
}

_TABLES = ("sources", "connections", "model", "extract", "output")
_NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
_VAR_RE = re.compile(r"\$\{([^}]*)\}")
_SCHEMES = ("duckdb", "sqlite", "postgresql")


def find_workspace(start: str) -> str:
    current = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(current, FILE_NAME)):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            raise ConfigError(
                f"{FILE_NAME}: no workspace found at or above {os.path.abspath(start)}"
            )
        current = parent


def _check_type(key, value, checker):
    if not checker(value):
        raise ConfigError(f"{key}: expected {_TYPE_NAMES[checker]}")


def _expand(key, value, environ):
    def repl(match):
        name = match.group(1)
        if name not in environ:
            raise ConfigError(
                f"{key}: environment variable {name} is not set"
            )
        return environ[name]

    return _VAR_RE.sub(repl, value)


def _read_table(data, table):
    raw = data.get(table, {})
    if not isinstance(raw, dict):
        raise ConfigError(f"{table}: expected a table")
    spec = _FORMAT[table]
    for key in raw:
        if key not in spec:
            raise ConfigError(f"{table}.{key}: unknown key")
    values = {}
    for key, (default, checker) in spec.items():
        value = raw.get(key, default)
        _check_type(f"{table}.{key}", value, checker)
        values[key] = value
    return values


def _read_connections(data, environ):
    raw = data.get("connections", [])
    if not isinstance(raw, list):
        raise ConfigError("connections: expected an array of tables")
    connections = []
    seen = set()
    for i, item in enumerate(raw):
        prefix = f"connections[{i}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{prefix}: expected a table")
        for key in item:
            if key not in _CONNECTION_FORMAT:
                raise ConfigError(f"{prefix}.{key}: unknown key")
        for key, checker in _CONNECTION_FORMAT.items():
            if key in item:
                _check_type(f"{prefix}.{key}", item[key], checker)
        if "name" not in item:
            raise ConfigError(f"{prefix}.name: required")
        name = item["name"]
        if not _NAME_RE.fullmatch(name):
            raise ConfigError(
                f"{prefix}.name: {name!r} does not match ^[a-z][a-z0-9_]*$"
            )
        if name in seen:
            raise ConfigError(f"{prefix}.name: duplicate connection name {name!r}")
        seen.add(name)
        if "url" not in item:
            raise ConfigError(f"{prefix}.url: required")
        url = _expand(f"{prefix}.url", item["url"], environ)
        if urlsplit(url).scheme not in _SCHEMES:
            raise ConfigError(
                f"{prefix}.url: scheme must be duckdb, sqlite or postgresql"
            )
        connections.append(
            Connection(name=name, url=url, schemas=list(item.get("schemas", [])))
        )
    return connections


def load_config(workspace: str, environ: dict | None = None) -> Config:
    if environ is None:
        environ = os.environ
    ws = os.path.abspath(workspace)
    path = os.path.join(ws, FILE_NAME)
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"{FILE_NAME}: not found at {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{FILE_NAME}: invalid TOML: {exc}") from None

    for table in data:
        if table not in _TABLES:
            raise ConfigError(f"{table}: unknown table")

    sources = _read_table(data, "sources")
    connections = _read_connections(data, environ)
    model = _read_table(data, "model")
    extract = _read_table(data, "extract")
    output = _read_table(data, "output")

    if extract["chunk_chars"] < 500:
        raise ConfigError("extract.chunk_chars: must be at least 500")
    if not 0 <= extract["overlap_chars"] < extract["chunk_chars"]:
        raise ConfigError(
            "extract.overlap_chars: must be >= 0 and below extract.chunk_chars"
        )
    if not 0 <= extract["min_confidence"] <= 1:
        raise ConfigError("extract.min_confidence: must be between 0 and 1")
    if not 1 <= extract["passes"] <= 5:
        raise ConfigError("extract.passes: must be between 1 and 5")
    if model["provider"] not in ("anthropic", "none"):
        raise ConfigError("model.provider: must be \"anthropic\" or \"none\"")
    if output["target"] not in ("duckdb", "postgres"):
        raise ConfigError("output.target: must be \"duckdb\" or \"postgres\"")
    if output["target"] == "postgres" and output["postgres_url"] == "":
        raise ConfigError(
            "output.postgres_url: required when output.target is postgres"
        )

    return Config(
        workspace=ws,
        sources=SourcesConfig(
            paths=[os.path.join(ws, p) for p in sources["paths"]],
            exclude=list(sources["exclude"]),
        ),
        connections=connections,
        model=ModelConfig(**model),
        extract=ExtractConfig(
            chunk_chars=extract["chunk_chars"],
            overlap_chars=extract["overlap_chars"],
            min_confidence=float(extract["min_confidence"]),
            passes=extract["passes"],
        ),
        output=OutputConfig(
            project_dir=os.path.join(ws, output["project_dir"]),
            target=output["target"],
            duckdb_path=os.path.join(ws, output["duckdb_path"]),
            postgres_url=_expand(
                "output.postgres_url", output["postgres_url"], environ
            ),
        ),
    )


_DEFAULT_TEXT = """\
# Factpull configuration. Every table and key is optional.

# Where source files are read from.
[sources]
paths = ["sources"]
exclude = []

# Database connections (zero or more). Example:
# [[connections]]
# name = "crm"
# url = "duckdb:///abs/path.duckdb"
# schemas = []

# Model used for extraction and schema design.
[model]
provider = "anthropic"
extract_model = "claude-sonnet-5-5"
schema_model = "claude-opus-5-5"
api_key_env = "ANTHROPIC_API_KEY"

# Fact extraction settings.
[extract]
chunk_chars = 6000
overlap_chars = 400
min_confidence = 0.5
passes = 2

# Output project and load target.
[output]
project_dir = "model"
target = "duckdb"
duckdb_path = "factpull.duckdb"
postgres_url = ""
"""


def default_config_text() -> str:
    return _DEFAULT_TEXT
