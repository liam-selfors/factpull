"""Table Modeler: turns table profiles and inclusions into a logical model."""

import importlib.util
import os
import sys


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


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
    dep_dir = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(dep_dir, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity, *, repo_root="."):
    tp = _load("table-profiler", repo_root)
    return tp.shorten_name(f"{entity}_key")


def build_model(profiles, inclusions, *, repo_root="."):
    fr = _load("fp-records", repo_root)
    tp = _load("table-profiler", repo_root)

    entity_types = []
    nullable_by_table = {}
    for profile in profiles:
        name = _get(profile, "name")
        source_id = _get(profile, "source_id")
        primary_key = list(_get(profile, "primary_key"))
        fields = []
        column_names = set()
        for column in _get(profile, "columns"):
            col_name = _get(column, "name")
            column_names.add(col_name)
            fields.append(
                fr.Field(
                    name=col_name,
                    type=_get(column, "type"),
                    nullable=(
                        False
                        if col_name in primary_key
                        else _get(column, "nullable")
                    ),
                    description=f'From column "{_get(column, "source_name")}".',
                    accepted_values=None,
                )
            )
        if not primary_key:
            key_name = surrogate_key_name(name, repo_root=repo_root)
            n = 2
            while key_name in column_names:
                key_name = tp.shorten_name(f"{name}_key_{n}")
                n += 1
            fields.insert(
                0,
                fr.Field(
                    name=key_name,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            primary_key = [key_name]
        nullable_by_table[name] = {f.name: f.nullable for f in fields}
        entity_types.append(
            fr.EntityType(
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
        if from_table not in nullable_by_table or to_table not in nullable_by_table:
            continue
        from_column = _get(inclusion, "from_column")
        to_column = _get(inclusion, "to_column")
        relationships.append(
            fr.Relationship(
                name=f"{from_table}_{from_column}",
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=nullable_by_table[from_table][from_column],
            )
        )

    return fr.LogicalModel(entity_types=entity_types, relationships=relationships)
