"""Table Modeler: turns table profiles and inclusions into a logical model."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return current
        current = parent


def _load(repo_root, slug, module_name):
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity):
    return f"{entity}_key"


def build_model(profiles, inclusions, *, repo_root="."):
    fp = _load(repo_root, "fp-records", "fp_records")
    _load(repo_root, "table-profiler", "table_profiler")

    entity_types = []
    fields_by_entity = {}
    for profile in profiles:
        name = _get(profile, "name")
        source_id = _get(profile, "source_id")
        columns = _get(profile, "columns")
        primary_key = list(_get(profile, "primary_key"))

        fields = []
        for column in columns:
            col_name = _get(column, "name")
            nullable = False if col_name in primary_key else _get(column, "nullable")
            fields.append(
                fp.Field(
                    name=col_name,
                    type=_get(column, "type"),
                    nullable=nullable,
                    description=f'From column "{_get(column, "source_name")}".',
                    accepted_values=None,
                )
            )

        if not primary_key:
            column_names = {_get(column, "name") for column in columns}
            base = surrogate_key_name(name)
            key_name = base
            n = 2
            while key_name in column_names:
                key_name = f"{base}_{n}"
                n += 1
            fields.insert(
                0,
                fp.Field(
                    name=key_name,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            primary_key = [key_name]

        entity_types.append(
            fp.EntityType(
                name=name,
                description=f"Rows of {source_id}.",
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )
        fields_by_entity[name] = {_get(f, "name"): f for f in fields}

    relationships = []
    for inclusion in inclusions:
        from_table = _get(inclusion, "from_table")
        to_table = _get(inclusion, "to_table")
        if from_table not in fields_by_entity or to_table not in fields_by_entity:
            continue
        from_column = _get(inclusion, "from_column")
        to_column = _get(inclusion, "to_column")
        from_field = fields_by_entity[from_table][from_column]
        relationships.append(
            fp.Relationship(
                name=f"{from_table}_{from_column}",
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=_get(from_field, "nullable"),
            )
        )

    return fp.LogicalModel(entity_types=entity_types, relationships=relationships)
