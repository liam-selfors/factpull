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
    while os.path.basename(current) != "gen":
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return os.path.dirname(current)


def _load(slug, module, repo_root):
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module + ".py")
    existing = sys.modules.get(module)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


def _records(repo_root):
    return _load("fp-records", "fp_records", repo_root)


def _profiler(repo_root):
    return _load("table-profiler", "table_profiler", repo_root)


def surrogate_key_name(entity, *, repo_root="."):
    tp = _profiler(repo_root)
    return tp.shorten_name(entity + "_key")


def build_model(profiles, inclusions, *, repo_root="."):
    fr = _records(repo_root)
    tp = _profiler(repo_root)

    entity_types = []
    fields_by_entity = {}
    for profile in profiles:
        entity = _get(profile, "name")
        source_id = _get(profile, "source_id")
        primary_key = list(_get(profile, "primary_key"))
        fields = []
        for column in _get(profile, "columns"):
            name = _get(column, "name")
            nullable = False if name in primary_key else _get(column, "nullable")
            fields.append(
                fr.Field(
                    name=name,
                    type=_get(column, "type"),
                    nullable=nullable,
                    description='From column "%s".' % _get(column, "source_name"),
                    accepted_values=None,
                )
            )
        if not primary_key:
            taken = {f.name for f in fields}
            key_name = surrogate_key_name(entity, repo_root=repo_root)
            n = 2
            while key_name in taken:
                key_name = tp.shorten_name("%s_key_%d" % (entity, n))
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
        entity_types.append(
            fr.EntityType(
                name=entity,
                description="Rows of %s." % source_id,
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )
        fields_by_entity[entity] = {f.name: f for f in fields}

    relationships = []
    for inclusion in inclusions:
        from_table = _get(inclusion, "from_table")
        to_table = _get(inclusion, "to_table")
        if from_table not in fields_by_entity or to_table not in fields_by_entity:
            continue
        from_column = _get(inclusion, "from_column")
        to_column = _get(inclusion, "to_column")
        relationships.append(
            fr.Relationship(
                name="%s_%s" % (from_table, from_column),
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=fields_by_entity[from_table][from_column].nullable,
            )
        )

    return fr.LogicalModel(entity_types=entity_types, relationships=relationships)
