"""dmt Writer: writes a logical model as a dmt project."""

import glob
import hashlib
import os
import re

import yaml

PASSWORD_ENV = "FACTPULL_PG_PASSWORD"

_URL_RE = re.compile(
    r"^postgresql://([^:@/]+)(?::([^@]*))?@([^:@/]+)(?::(\d+))?/([^/]+)$"
)


class WriteError(ValueError):
    pass


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _fk_name(from_entity, rel_name):
    name = "fk_%s_%s" % (from_entity, rel_name)
    if len(name) > 63:
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
        name = name[:54] + "_" + digest
    return name


def _column(field):
    col = {
        "name": _get(field, "name"),
        "type": _get(field, "type"),
        "nullable": _get(field, "nullable"),
        "description": _get(field, "description") or "",
    }
    accepted = _get(field, "accepted_values")
    if accepted is not None:
        col["accepted_values"] = list(accepted)
    return col


def model_document(model, schema, *, repo_root="."):
    entity_types = _get(model, "entity_types")
    names = [_get(et, "name") for et in entity_types]
    fks = {name: [] for name in names}
    for rel in _get(model, "relationships"):
        from_entity = _get(rel, "from_entity")
        to_entity = _get(rel, "to_entity")
        for ent in (from_entity, to_entity):
            if ent not in fks:
                raise WriteError(
                    "relationship %r refers to unknown entity type %s"
                    % (_get(rel, "name"), ent)
                )
        fks[from_entity].append({
            "name": _fk_name(from_entity, _get(rel, "name")),
            "columns": list(_get(rel, "from_fields")),
            "references": "ref('%s')" % to_entity,
            "referenced_columns": list(_get(rel, "to_fields")),
        })
    entities = []
    for et in entity_types:
        name = _get(et, "name")
        entity = {
            "name": name,
            "schema": schema,
            "description": _get(et, "description") or "",
            "columns": [_column(f) for f in _get(et, "fields")],
        }
        pk = list(_get(et, "primary_key"))
        if pk:
            entity["primary_key"] = pk
        if fks[name]:
            entity["foreign_keys"] = fks[name]
        entities.append(entity)
    return {"version": 1, "entities": entities}


def profile_document(target, duckdb_path, postgres_url):
    if target == "duckdb":
        output = {"type": "duckdb", "path": duckdb_path, "schema": "main"}
    elif target == "postgres":
        m = _URL_RE.match(postgres_url)
        if m is None:
            raise WriteError("postgres_url does not parse as "
                             "postgresql://user[:password]@host[:port]/dbname")
        user, _password, host, port, dbname = m.groups()
        output = {
            "type": "postgres",
            "host": host,
            "port": int(port) if port else 5432,
            "user": user,
            "password": "{{ env_var('%s', '') }}" % PASSWORD_ENV,
            "dbname": dbname,
            "schema": "public",
        }
    else:
        raise WriteError("unknown target: %s" % target)
    return {"factpull": {"target": "dev", "outputs": {"dev": output}}}


def _dump(doc, path):
    text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True,
                          default_flow_style=False)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def write_project(model, project_dir, target, duckdb_path, postgres_url, *,
                  repo_root="."):
    profile = profile_document(target, duckdb_path, postgres_url)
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
    for old in glob.glob(os.path.join(glob.escape(models_dir), "factpull*.yml")):
        os.remove(old)
    paths = [
        os.path.abspath(os.path.join(project_dir, "dmt_project.yml")),
        os.path.abspath(os.path.join(project_dir, "profiles.yml")),
        os.path.abspath(os.path.join(models_dir, "factpull.yml")),
    ]
    for doc, path in zip((project, profile, model_doc), paths):
        _dump(doc, path)
    return paths
