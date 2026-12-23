# hotdocs-criterion: sha256:f750d6aa0195878ff4eca6158334bd063b2c60ca552621affe3f4fc5b7da88dc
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


def _gen_dir():
    return next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _entity_types(fp_records, tables):
    result = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        pk = list(field(profile, "primary_key"))
        fields = []
        if not pk:
            fields.append(fp_records.Field(name=name + "_key", type="bigint"))
        for col in field(profile, "columns"):
            fields.append(fp_records.Field(name=field(col, "name"), type="string"))
        result.append(
            fp_records.EntityType(
                name=name,
                fields=fields,
                primary_key=pk if pk else [name + "_key"],
            )
        )
    return result


def test_ac_ting_004_log_table_batches_rows_and_provenance(tmp_path):
    repo_root = str(_gen_dir().parent)
    fp_records = _load_dep("fp-records")

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    log_path = sources_dir / "desk.log"
    log_path.write_bytes(
        (
            "2001-03-30 09:14:02,250 INFO deal D-101 approved\n"
            "2001-03-30 09:14:03 ERROR pricing failed\n"
            "  at quote()\n"
        ).encode("utf-8")
    )

    source = fp_records.Source(
        source_id="sources/desk.log",
        kind="log",
        path=str(log_path),
        content_hash="0" * 64,
    )

    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types(fp_records, tables)

    batches = table_ingest.table_batches(entity_types, tables, repo_root=repo_root)

    desk = [b for b in batches if field(b, "entity") == "desk"]
    assert len(desk) == 1
    batch = desk[0]
    assert len(list(field(batch, "rows"))) == 2

    provenance = list(field(batch, "provenance"))
    simplified = [
        (
            field(p, "entity_key"),
            field(p, "field"),
            field(p, "location"),
            field(p, "quote"),
        )
        for p in provenance
    ]

    assert (
        "2",
        "message",
        "line 2, field message",
        "pricing failed\n  at quote()",
    ) in simplified
    assert (
        "1",
        "time",
        "line 1, field time",
        "2001-03-30 09:14:02,250",
    ) in simplified