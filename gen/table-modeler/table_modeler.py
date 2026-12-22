"""Table Modeler: turns table profiles and inclusions into a logical model."""

import importlib.util
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    target = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == target:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity, *, repo_root="."):
    profiler = _load("table-profiler", repo_root)
    return profiler.shorten_name(entity + "_key")


def _file_name(source_id):
    return source_id.replace("\\", "/").rsplit("/", 1)[-1]


def build_model(profiles, inclusions, *, repo_root="."):
    records = _load("fp-records", repo_root)
    profiler = _load("table-profiler", repo_root)

    entity_types = []
    entities_by_name = {}
    for profile in profiles:
        name = _get(profile, "name")
        source_id = _get(profile, "source_id")
        primary_key = list(_get(profile, "primary_key"))
        fields = []
        for column in _get(profile, "columns"):
            col_name = _get(column, "name")
            fields.append(
                records.Field(
                    name=col_name,
                    type=_get(column, "type"),
                    nullable=False if col_name in primary_key else _get(column, "nullable"),
                    description='From column "%s".' % _get(column, "source_name"),
                    accepted_values=None,
                )
            )
        if not primary_key:
            taken = {f.name for f in fields}
            key_name = surrogate_key_name(name, repo_root=repo_root)
            n = 2
            while key_name in taken:
                key_name = profiler.shorten_name("%s_key_%d" % (name, n))
                n += 1
            fields.insert(
                0,
                records.Field(
                    name=key_name,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            primary_key = [key_name]
        entity = records.EntityType(
            name=name,
            description="Rows of %s." % _file_name(source_id),
            primary_key=primary_key,
            fields=fields,
            source_ids=[source_id],
        )
        entity_types.append(entity)
        entities_by_name[name] = entity

    relationships = []
    for inclusion in inclusions:
        from_table = _get(inclusion, "from_table")
        from_column = _get(inclusion, "from_column")
        to_table = _get(inclusion, "to_table")
        to_column = _get(inclusion, "to_column")
        if from_table not in entities_by_name or to_table not in entities_by_name:
            continue
        from_field = next(
            f for f in entities_by_name[from_table].fields if f.name == from_column
        )
        relationships.append(
            records.Relationship(
                name="%s_%s" % (from_table, from_column),
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=from_field.nullable,
            )
        )

    return records.LogicalModel(entity_types=entity_types, relationships=relationships)
