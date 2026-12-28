# hotdocs-criterion: sha256:78c24b18e1d706066bd95228a3788a69e7740a71a9a221bff10738dd56d84016
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import table_ingest


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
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
                fields=fields,
                primary_key=primary_key if primary_key else [name + "_key"],
            )
        )
    return result


def test_ac_ting_004_log_table_batch_rows_and_provenance(tmp_path):
    fp_records = _load_dependency("fp-records")

    repo_root = str(tmp_path)
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    content = (
        "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
        "2001-03-30 09:14:03 ERROR pricing failed\n"
        "  at quote()\n"
    )
    data = content.encode("utf-8")
    log_path = sources_dir / "desk.log"
    log_path.write_bytes(data)

    source = fp_records.source_from_dict(
        {
            "source_id": "sources/desk.log",
            "kind": "log",
            "path": str(log_path.resolve()),
            "content_hash": hashlib.sha256(data).hexdigest(),
            "media_type": "text/plain",
            "meta": {},
        }
    )

    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types(fp_records, tables)

    batches = table_ingest.table_batches(entity_types, tables, repo_root=repo_root)

    desk = [b for b in batches if field(b, "entity") == "desk"]
    assert len(desk) == 1
    batch = desk[0]
    assert len(list(field(batch, "rows"))) == 2

    provenance = list(field(batch, "provenance"))

    def matches(row, entity_key, fname, location, quote):
        return (
            field(row, "entity_key") == entity_key
            and field(row, "field") == fname
            and field(row, "location") == location
            and field(row, "quote") == quote
        )

    assert any(
        matches(r, "2", "message", "line 2, field message", "pricing failed\n  at quote()")
        for r in provenance
    ), [
        (field(r, "entity_key"), field(r, "field"), field(r, "location"), field(r, "quote"))
        for r in provenance
    ]
    assert any(
        matches(r, "1", "time", "line 1, field time", "2001-03-30 09:14:02,250")
        for r in provenance
    ), [
        (field(r, "entity_key"), field(r, "field"), field(r, "location"), field(r, "quote"))
        for r in provenance
    ]