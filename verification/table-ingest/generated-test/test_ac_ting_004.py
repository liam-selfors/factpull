# hotdocs-criterion: sha256:8ddc4636ee9dd8ba566dbaf88ae137c8aba452a9745a1c8991174565021b1015
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import table_ingest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug, module_name):
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug, module_name).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _entity_types(fp_records, tables):
    result = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        primary_key = list(field(profile, "primary_key"))
        fields = []
        if not primary_key:
            fields.append(fp_records.Field(name=name + "_key", type="bigint"))
        for column in field(profile, "columns"):
            fields.append(fp_records.Field(name=field(column, "name"), type="string"))
        result.append(
            fp_records.EntityType(
                name=name,
                primary_key=primary_key if primary_key else [name + "_key"],
                fields=fields,
            )
        )
    return result


def test_ac_ting_004_log_table_batches_locations_and_written_quotes(tmp_path):
    fp_records = _load_dependency("fp-records")

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    log_path = sources_dir / "desk.log"
    content = (
        "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
        "2001-03-30 09:14:03 ERROR pricing failed\n"
        "  at quote()\n"
    )
    data = content.encode("utf-8")
    log_path.write_bytes(data)

    source = fp_records.Source(
        source_id="sources/desk.log",
        kind="log",
        path=str(log_path.resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
    )

    repo_root = str(tmp_path)
    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types(fp_records, tables)

    batches = table_ingest.table_batches(entity_types, tables, repo_root=repo_root)

    desk = [b for b in batches if field(b, "entity") == "desk"]
    assert len(desk) == 1
    batch = desk[0]
    assert len(list(field(batch, "rows"))) == 2

    provenance = list(field(batch, "provenance"))

    def matches(row, entity_key, field_name, location, quote):
        return (
            field(row, "entity_key") == entity_key
            and field(row, "field") == field_name
            and field(row, "location") == location
            and field(row, "quote") == quote
        )

    assert any(
        matches(r, "2", "message", "line 2, field message", "pricing failed\n  at quote()")
        for r in provenance
    ), provenance
    assert any(
        matches(r, "1", "time", "line 1, field time", "2001-03-30 09:14:02,250")
        for r in provenance
    ), provenance