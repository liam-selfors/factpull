"""Table Modeler: turns table profiles and inclusions into a logical model."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity):
    return f"{entity}_key"


def build_model(profiles, inclusions, *, repo_root="."):
    fp_records = _load("fp-records", repo_root)
    _load("table-profiler", repo_root)

    entity_types = []
    fields_by_entity = {}
    for profile in profiles:
        name = _get(profile, "name")
        source_id = _get(profile, "source_id")
        primary_key = list(_get(profile, "primary_key"))
        fields = []
        for column in _get(profile, "columns"):
            col_name = _get(column, "name")
            fields.append(
                fp_records.Field(
                    name=col_name,
                    type=_get(column, "type"),
                    nullable=False if col_name in primary_key else _get(column, "nullable"),
                    description=f'From column "{_get(column, "source_name")}".',
                    accepted_values=None,
                )
            )
        if not primary_key:
            taken = {f.name for f in fields}
            key_name = surrogate_key_name(name)
            n = 2
            while key_name in taken:
                key_name = f"{surrogate_key_name(name)}_{n}"
                n += 1
            fields.insert(
                0,
                fp_records.Field(
                    name=key_name,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            primary_key = [key_name]
        fields_by_entity[name] = {f.name: f for f in fields}
        entity_types.append(
            fp_records.EntityType(
                name=name,
                description=f"Rows of {source_id}.",
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )

    relationships = []
    for inclusion in inclusions:
        from_table = _get(inclusion, "from_table")
        to_table = _get(inclusion, "to_table")
        if from_table not in fields_by_entity or to_table not in fields_by_entity:
            continue
        from_column = _get(inclusion, "from_column")
        relationships.append(
            fp_records.Relationship(
                name=f"{from_table}_{from_column}",
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[_get(inclusion, "to_column")],
                nullable=fields_by_entity[from_table][from_column].nullable,
            )
        )

    return fp_records.LogicalModel(entity_types=entity_types, relationships=relationships)
