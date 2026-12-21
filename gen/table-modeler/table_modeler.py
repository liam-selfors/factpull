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
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    dep_dir = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(dep_dir, module_name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity, *, repo_root="."):
    tp = _load("table-profiler", repo_root)
    return tp.shorten_name(entity + "_key")


def _surrogate_name(entity, column_names, tp):
    name = tp.shorten_name(entity + "_key")
    n = 2
    while name in column_names:
        name = tp.shorten_name("%s_key_%d" % (entity, n))
        n += 1
    return name


def build_model(profiles, inclusions, *, repo_root="."):
    rec = _load("fp-records", repo_root)
    tp = _load("table-profiler", repo_root)

    entity_types = []
    nullability = {}
    for profile in profiles:
        entity = _get(profile, "name")
        source_id = _get(profile, "source_id")
        primary_key = list(_get(profile, "primary_key"))
        columns = _get(profile, "columns")

        fields = []
        for column in columns:
            col_name = _get(column, "name")
            fields.append(
                rec.Field(
                    name=col_name,
                    type=_get(column, "type"),
                    nullable=False if col_name in primary_key else _get(column, "nullable"),
                    description='From column "%s".' % _get(column, "source_name"),
                    accepted_values=None,
                )
            )

        if not primary_key:
            key_name = _surrogate_name(
                entity, {_get(c, "name") for c in columns}, tp
            )
            fields.insert(
                0,
                rec.Field(
                    name=key_name,
                    type="bigint",
                    nullable=False,
                    description="Row number in the source, from 1.",
                    accepted_values=None,
                ),
            )
            primary_key = [key_name]

        for f in fields:
            nullability[(entity, f.name)] = f.nullable

        entity_types.append(
            rec.EntityType(
                name=entity,
                description="Rows of %s." % source_id,
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )

    entity_names = {e.name for e in entity_types}
    relationships = []
    for inc in inclusions:
        from_table = _get(inc, "from_table")
        to_table = _get(inc, "to_table")
        if from_table not in entity_names or to_table not in entity_names:
            continue
        from_column = _get(inc, "from_column")
        to_column = _get(inc, "to_column")
        relationships.append(
            rec.Relationship(
                name="%s_%s" % (from_table, from_column),
                from_entity=from_table,
                from_fields=[from_column],
                to_entity=to_table,
                to_fields=[to_column],
                nullable=nullability.get((from_table, from_column)),
            )
        )

    return rec.LogicalModel(entity_types=entity_types, relationships=relationships)
