"""Write a Factpull logical model as a dmt project.

Writes ``dmt_project.yml``, ``profiles.yml`` and ``models/factpull.yml``
so that dmt can compile, deploy and test the model.
"""

import hashlib
import os
import re
from urllib.parse import unquote

import yaml

PASSWORD_ENV = "FACTPULL_PG_PASSWORD"

_PASSWORD_TEMPLATE = (
    "{{ env_var('"
    + PASSWORD_ENV
    + r"', '').encode('unicode_escape').decode().replace('\x22', '\x5cx22') }}"
)

_URL_RE = re.compile(
    r"postgresql://"
    r"(?P<user>[^:/?#@]+)"
    r"(?::(?P<password>[^/?#@]*))?"
    r"@(?P<host>[^:/?#@]+)"
    r"(?::(?P<port>[0-9]+))?"
    r"/(?P<dbname>[^/?#@]+)"
)

_LITERAL_RE = re.compile(r"\{(?=[{%#])")
_LITERAL_BRACE = "{% raw %}{{% endraw %}"


class WriteError(ValueError):
    """Raised when a dmt project cannot be written from the given inputs."""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _fk_name(from_entity, rel_name):
    name = "fk_" + from_entity + "_" + rel_name
    if len(name) > 63:
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
        name = name[:54] + "_" + digest
    return name


def model_document(model, schema, *, repo_root="."):
    """Return the dmt model document for ``model`` in ``schema``."""
    entity_types = list(_get(model, "entity_types"))
    relationships = list(_get(model, "relationships"))
    names = [_get(e, "name") for e in entity_types]

    fks = {name: [] for name in names}
    for rel in relationships:
        from_entity = _get(rel, "from_entity")
        to_entity = _get(rel, "to_entity")
        for entity in (from_entity, to_entity):
            if entity not in fks:
                raise WriteError(
                    "relationship "
                    + str(_get(rel, "name"))
                    + " refers to entity type "
                    + str(entity)
                    + ", which the model does not have"
                )
        fks[from_entity].append(
            {
                "name": _fk_name(from_entity, _get(rel, "name")),
                "columns": list(_get(rel, "from_fields")),
                "references": "ref('" + to_entity + "')",
                "referenced_columns": list(_get(rel, "to_fields")),
            }
        )

    entities = []
    for et in entity_types:
        description = _get(et, "description")
        columns = []
        for field in _get(et, "fields"):
            field_description = _get(field, "description")
            column = {
                "name": _get(field, "name"),
                "type": _get(field, "type"),
                "nullable": _get(field, "nullable"),
                "description": "" if field_description is None else field_description,
            }
            accepted = _get(field, "accepted_values")
            if accepted is not None:
                column["accepted_values"] = list(accepted)
            columns.append(column)
        entity = {
            "name": _get(et, "name"),
            "schema": schema,
            "description": "" if description is None else description,
            "columns": columns,
        }
        primary_key = list(_get(et, "primary_key"))
        if primary_key:
            entity["primary_key"] = primary_key
        entity_fks = fks[_get(et, "name")]
        if entity_fks:
            entity["foreign_keys"] = entity_fks
        entities.append(entity)

    return {"version": 1, "entities": entities}


def profile_document(target, duckdb_path, postgres_url):
    """Return the dmt profiles document for ``target``."""
    if target == "duckdb":
        output = {"type": "duckdb", "path": duckdb_path, "schema": "main"}
    elif target == "postgres":
        match = _URL_RE.fullmatch(postgres_url)
        if match is None:
            raise WriteError(
                "postgres_url does not parse as "
                "postgresql://user[:password]@host[:port]/dbname "
                "with /, ?, # and @ percent-encoded in user, password and dbname"
            )
        port = match.group("port")
        output = {
            "type": "postgres",
            "host": match.group("host"),
            "port": 5432 if port is None else int(port),
            "user": unquote(match.group("user")),
            "password": _PASSWORD_TEMPLATE,
            "dbname": unquote(match.group("dbname")),
            "schema": "public",
        }
    else:
        raise WriteError(
            "unsupported target " + str(target) + "; expected duckdb or postgres"
        )
    return {"factpull": {"target": "dev", "outputs": {"dev": output}}}


def _dump(doc):
    return yaml.safe_dump(
        doc, sort_keys=False, allow_unicode=True, default_flow_style=False
    )


def _literal(text):
    return _LITERAL_RE.sub(_LITERAL_BRACE, text)


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def write_project(model, project_dir, target, duckdb_path, postgres_url, *, repo_root="."):
    """Write the dmt project for ``model`` and return the three file paths."""
    profile = profile_document(target, duckdb_path, postgres_url)
    schema = "main" if target == "duckdb" else "public"
    model_doc = model_document(model, schema, repo_root=repo_root)
    project_doc = {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": schema},
    }

    output = dict(profile["factpull"]["outputs"]["dev"])
    if target == "postgres":
        output["password"] = ""
    profile_text = _literal(
        _dump({"factpull": {"target": "dev", "outputs": {"dev": output}}})
    )
    if target == "postgres":
        profile_text = profile_text.replace(
            "\n      password: ''\n",
            '\n      password: "' + _PASSWORD_TEMPLATE + '"\n',
            1,
        )

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    for name in sorted(os.listdir(models_dir)):
        if name.startswith("factpull") and name.endswith(".yml"):
            os.unlink(os.path.join(models_dir, name))

    project_path = os.path.abspath(os.path.join(project_dir, "dmt_project.yml"))
    profiles_path = os.path.abspath(os.path.join(project_dir, "profiles.yml"))
    model_path = os.path.abspath(os.path.join(models_dir, "factpull.yml"))

    _write(project_path, _literal(_dump(project_doc)))
    _write(profiles_path, profile_text)
    _write(model_path, _literal(_dump(model_doc)))

    return [project_path, profiles_path, model_path]
