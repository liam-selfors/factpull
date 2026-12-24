# hotdocs-criterion: sha256:f1bcda99fc4eb1d4844d5eb421904de7fe969567733dbac8d4d933cfce1f916f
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


def _dep_path(slug):
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    return (flat if flat.is_file() else base / module_name / "__init__.py"), module_name


def _get_dep(slug):
    path, module_name = _dep_path(slug)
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


def test_ac_ting_004_log_table_batches_locations_and_written_quotes(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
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

    fp_records = _get_dep("fp-records")
    source = fp_records.Source(
        source_id="sources/desk.log",
        kind="log",
        path=str(log_path),
        content_hash="0" * 64,
    )

    tables = table_ingest.read_tables([source], repo_root=str(repo_root))
    entity_types = _entity_types(fp_records, tables)

    batches = table_ingest.table_batches(entity_types, tables, repo_root=str(repo_root))

    desk = [b for b in batches if field(b, "entity") == "desk"]
    assert len(desk) == 1
    batch = desk[0]
    assert len(list(field(batch, "rows"))) == 2

    prov = list(field(batch, "provenance"))

    def matches(p, key, fld, loc, quote):
        return (
            field(p, "entity_key") == key
            and field(p, "field") == fld
            and field(p, "location") == loc
            and field(p, "quote") == quote
        )

    assert any(
        matches(p, "2", "message", "line 2, field message", "pricing failed\n  at quote()")
        for p in prov
    ), [(field(p, "entity_key"), field(p, "field"), field(p, "location"), field(p, "quote")) for p in prov]
    assert any(
        matches(p, "1", "time", "line 1, field time", "2001-03-30 09:14:02,250")
        for p in prov
    ), [(field(p, "entity_key"), field(p, "field"), field(p, "location"), field(p, "quote")) for p in prov]