"""Table Modeler: builds a logical model from table profiles and inclusions."""

import importlib.util
import os
import sys


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity):
    return entity + "_key"


def build_model(profiles, inclusions, *, repo_root="."):
    records = _load("fp-records", repo_root)
    _load("table-profiler", repo_root)

    entity_types = []
    nullables = {}
    for profile in profiles:
        entity = _get(profile, "name")
        source_id = _get(profile, "source_id")
        columns = _get(profile, "columns")
        primary_key = list(_get(profile, "primary_key"))

        fields = []
        field_nullables = {}
        for column in columns:
            name = _get(column, "name")
            nullable = False if name in primary_key else _get(column, "nullable")
            field_nullables[name] = nullable
            fields.append(
                records.Field(
                    name=name,
                    type=_get(column, "type"),
                    nullable=nullable,
                    description='From column "%s".' % _get(column, "source_name"),
                    accepted_values=None,
                )
            )

        if not primary_key:
            base = surrogate_key_name(entity)
            key = base
            suffix = 2
            while key in field_nullables:
                key = "%s_%d" % (base, suffix)
                suffix += 1
            fields.insert(
                0,
                records.Field(
                    name=key,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            field_nullables[key] = False
            primary_key = [key]

        nullables[entity] = field_nullables
        entity_types.append(
            records.EntityType(
                name=entity,
                description="Rows of %s." % source_id,
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )

    relationships = []
    for inclusion in inclusions:
        from_table = _get(inclusion, "from_table")
        from_column = _get(inclusion, "from_column")
        to_table = _get(inclusion, "to_table")
        to_column = _get(inclusion, "to_column")
        if from_table not in nullables or to_table not in nullables:
            continue
        relationships.append(
            records.Relationship(
                name="%s_%s" % (from_table, from_column),
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=nullables[from_table][from_column],
            )
        )

    return records.LogicalModel(entity_types=entity_types, relationships=relationships)
