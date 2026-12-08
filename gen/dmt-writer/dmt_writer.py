"""dmt Writer: writes a logical model as a dmt project."""

import glob
import importlib.util
import os
import re
import sys

import yaml

PASSWORD_ENV = "FACTPULL_PG_PASSWORD"

_DEP_SLUG = "fp-records"
_DEP_MODULE = "fp_records"

_PG_URL = re.compile(
    r"postgresql://([^:@/]+)(?::[^@/]*)?@([^:@/]+)(?::(\d+))?/([^/]+)"
)


class WriteError(ValueError):
    """Raised when a dmt project cannot be written."""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    current = os.path.dirname(os.path.realpath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load_dependency(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        tool_root = _tool_root()
        if tool_root is not None:
            dep_dir = os.path.join(tool_root, "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def model_document(model, schema, *, repo_root="."):
    fp_records = _load_dependency(repo_root)
    data = fp_records.to_dict(model)
    entity_types = _get(data, "entity_types")
    relationships = _get(data, "relationships")

    names = [_get(et, "name") for et in entity_types]
    foreign_keys = {name: [] for name in names}
    for rel in relationships:
        rel_name = _get(rel, "name")
        from_entity = _get(rel, "from_entity")
        to_entity = _get(rel, "to_entity")
        for entity in (from_entity, to_entity):
            if entity not in foreign_keys:
                raise WriteError(
                    f"relationship {rel_name!r} refers to unknown entity type {entity!r}"
                )
        foreign_keys[from_entity].append(
            {
                "name": f"fk_{from_entity}_{rel_name}",
                "columns": list(_get(rel, "from_fields")),
                "references": f"ref('{to_entity}')",
                "referenced_columns": list(_get(rel, "to_fields")),
            }
        )

    entities = []
    for et in entity_types:
        name = _get(et, "name")
        columns = []
        for field in _get(et, "fields"):
            column = {
                "name": _get(field, "name"),
                "type": _get(field, "type"),
                "nullable": _get(field, "nullable"),
                "description": _get(field, "description") or "",
            }
            accepted = _get(field, "accepted_values")
            if accepted is not None:
                column["accepted_values"] = list(accepted)
            columns.append(column)
        entity = {
            "name": name,
            "schema": schema,
            "description": _get(et, "description") or "",
            "columns": columns,
        }
        primary_key = list(_get(et, "primary_key"))
        if primary_key:
            entity["primary_key"] = primary_key
        if foreign_keys[name]:
            entity["foreign_keys"] = foreign_keys[name]
        entities.append(entity)

    return {"version": 1, "entities": entities}


def profile_document(target, duckdb_path, postgres_url):
    if target == "duckdb":
        output = {"type": "duckdb", "path": duckdb_path, "schema": "main"}
    elif target == "postgres":
        match = _PG_URL.fullmatch(postgres_url)
        if match is None:
            raise WriteError("postgres_url does not parse as "
                             "postgresql://user[:password]@host[:port]/dbname")
        user, host, port, dbname = match.groups()
        output = {
            "type": "postgres",
            "host": host,
            "port": int(port) if port else 5432,
            "user": user,
            "password": "{{ env_var('" + PASSWORD_ENV + "', '') }}",
            "dbname": dbname,
            "schema": "public",
        }
    else:
        raise WriteError(f"unknown target {target!r}: expected duckdb or postgres")
    return {"factpull": {"target": "dev", "outputs": {"dev": output}}}


def _dump(doc, path):
    text = yaml.safe_dump(
        doc, sort_keys=False, allow_unicode=True, default_flow_style=False
    )
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_project(model, project_dir, target, duckdb_path, postgres_url, *, repo_root="."):
    profiles = profile_document(target, duckdb_path, postgres_url)
    schema = "main" if target == "duckdb" else "public"
    model_doc = model_document(model, schema, repo_root=repo_root)
    project = {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": schema},
    }

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    for old in sorted(glob.glob(os.path.join(glob.escape(models_dir), "factpull*.yml"))):
        os.remove(old)

    paths = [
        os.path.abspath(os.path.join(project_dir, "dmt_project.yml")),
        os.path.abspath(os.path.join(project_dir, "profiles.yml")),
        os.path.abspath(os.path.join(models_dir, "factpull.yml")),
    ]
    for doc, path in zip((project, profiles, model_doc), paths):
        _dump(doc, path)
    return paths
