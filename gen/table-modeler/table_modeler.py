"""Table Modeler: turns table profiles and inclusions into a logical model."""

import importlib.util
import sys
from pathlib import Path


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    p = Path(__file__).resolve().parent
    while p.name != "gen" and p != p.parent:
        p = p.parent
    return p.parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    path = (directory / (module_name + ".py")).resolve()
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def surrogate_key_name(entity, *, repo_root="."):
    tp = _load("table-profiler", repo_root)
    return tp.shorten_name(entity + "_key")


def build_model(profiles, inclusions, *, repo_root="."):
    fr = _load("fp-records", repo_root)
    tp = _load("table-profiler", repo_root)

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
                fr.Field(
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
                key_name = tp.shorten_name("%s_key_%d" % (name, n))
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
                name=name,
                description="Rows of %s." % source_id,
                primary_key=primary_key,
                fields=fields,
                source_ids=[source_id],
            )
        )
        fields_by_entity[name] = {f.name: f for f in fields}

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
