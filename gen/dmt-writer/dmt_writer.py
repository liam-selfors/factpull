"""dmt Writer: writes a logical model as a dmt project."""

import glob
import os
import re

import yaml

PASSWORD_ENV = "FACTPULL_PG_PASSWORD"

_POSTGRES_URL = re.compile(
    r"postgresql://(?P<user>[^:@/]+)(?::[^@]*)?@(?P<host>[^:@/]+)"
    r"(?::(?P<port>\d+))?/(?P<dbname>[^/]+)"
)


class WriteError(ValueError):
    pass


def model_document(model, schema, *, repo_root="."):
    names = {entity.name for entity in model.entity_types}
    for relationship in model.relationships:
        for entity_name in (relationship.from_entity, relationship.to_entity):
            if entity_name not in names:
                raise WriteError(
                    "relationship %s names entity %s, which has no entity type"
                    % (relationship.name, entity_name)
                )
    entities = []
    for entity in model.entity_types:
        columns = []
        for field in entity.fields:
            column = {
                "name": field.name,
                "type": field.type,
                "nullable": field.nullable,
                "description": field.description or "",
            }
            if field.accepted_values is not None:
                column["accepted_values"] = list(field.accepted_values)
            columns.append(column)
        document = {
            "name": entity.name,
            "schema": schema,
            "description": entity.description or "",
            "columns": columns,
        }
        if entity.primary_key:
            document["primary_key"] = list(entity.primary_key)
        foreign_keys = [
            {
                "name": "fk_%s_%s" % (relationship.from_entity, relationship.name),
                "columns": list(relationship.from_fields),
                "references": "ref('%s')" % relationship.to_entity,
                "referenced_columns": list(relationship.to_fields),
            }
            for relationship in model.relationships
            if relationship.from_entity == entity.name
        ]
        if foreign_keys:
            document["foreign_keys"] = foreign_keys
        entities.append(document)
    return {"version": 1, "entities": entities}


def profile_document(target, duckdb_path, postgres_url):
    if target == "duckdb":
        output = {"type": "duckdb", "path": duckdb_path, "schema": "main"}
    elif target == "postgres":
        match = _POSTGRES_URL.fullmatch(postgres_url)
        if match is None:
            raise WriteError(
                "postgres_url does not parse as "
                "postgresql://user[:password]@host[:port]/dbname"
            )
        output = {
            "type": "postgres",
            "host": match.group("host"),
            "port": int(match.group("port") or 5432),
            "user": match.group("user"),
            "password": "{{ env_var('%s', '') }}" % PASSWORD_ENV,
            "dbname": match.group("dbname"),
            "schema": "public",
        }
    else:
        raise WriteError("unknown target: %s" % (target,))
    return {"factpull": {"target": "dev", "outputs": {"dev": output}}}


def write_project(model, project_dir, target, duckdb_path, postgres_url, *, repo_root="."):
    profile = profile_document(target, duckdb_path, postgres_url)
    schema = profile["factpull"]["outputs"]["dev"]["schema"]
    project = {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": schema},
    }
    document = model_document(model, schema, repo_root=repo_root)

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    for stale in glob.glob(os.path.join(glob.escape(models_dir), "factpull*.yml")):
        os.remove(stale)

    paths = []
    for relative, doc in (
        ("dmt_project.yml", project),
        ("profiles.yml", profile),
        (os.path.join("models", "factpull.yml"), document),
    ):
        path = os.path.abspath(os.path.join(project_dir, relative))
        text = yaml.safe_dump(
            doc, sort_keys=False, allow_unicode=True, default_flow_style=False
        )
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        paths.append(path)
    return paths
