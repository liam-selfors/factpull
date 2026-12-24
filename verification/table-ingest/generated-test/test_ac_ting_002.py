# hotdocs-criterion: sha256:fed57fcaf539fb9f281a1343ad136f0d857e853406968049a0e1588a9a99f66e
import importlib.util
import os
import sys
import types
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


def _repo_root_and_fp_records():
    cwd = Path(os.getcwd())
    if (cwd / "gen" / "fp-records").is_dir():
        root = cwd
    else:
        gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
        root = gen.parent
    base = root / "gen" / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None) and Path(existing.__file__).resolve() == path:
        module = existing
    else:
        module = load_module(str(path), "fp_records")
    return str(root), module


def test_ac_ting_002_table_batches_surrogate_key_rows_and_provenance(tmp_path):
    repo_root, fp_records = _repo_root_and_fp_records()

    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    csv_path = src_dir / "events.csv"
    csv_path.write_bytes(b"what,who\n\nopen,Ada\nclose,\n")

    source = fp_records.source_from_dict({
        "source_id": "sources/events.csv",
        "kind": "table",
        "path": str(csv_path),
        "content_hash": "0" * 64,
        "media_type": "text/csv",
        "meta": {},
    })

    tables = table_ingest.read_tables([source], repo_root=repo_root)

    entity_types = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        pk = list(field(profile, "primary_key"))
        fields = []
        if not pk:
            fields.append(fp_records.Field(name=name + "_key", type="bigint"))
        for col in field(profile, "columns"):
            fields.append(fp_records.Field(name=field(col, "name"), type="string"))
        entity_types.append(fp_records.EntityType(
            name=name,
            fields=fields,
            primary_key=pk if pk else [name + "_key"],
        ))

    batches = table_ingest.table_batches(entity_types, tables, repo_root=repo_root)

    assert len(batches) == 1
    batch = batches[0]
    assert field(batch, "entity") == "events"
    assert list(field(batch, "columns")) == ["events_key", "what", "who"]
    assert list(field(batch, "types")) == ["bigint", "string", "string"]
    assert [list(r) for r in field(batch, "rows")] == [
        ["1", "open", "Ada"],
        ["2", "close", None],
    ]

    provenance = field(batch, "provenance")
    assert isinstance(provenance, types.GeneratorType)

    rows = list(provenance)
    got = [
        (
            field(p, "entity"),
            field(p, "entity_key"),
            field(p, "field"),
            field(p, "source_id"),
            field(p, "location"),
            field(p, "quote"),
            field(p, "confidence"),
        )
        for p in rows
    ]
    assert got == [
        ("events", "1", "what", "sources/events.csv", "line 3, column what", "open", 1.0),
        ("events", "1", "who", "sources/events.csv", "line 3, column who", "Ada", 1.0),
        ("events", "2", "what", "sources/events.csv", "line 4, column what", "close", 1.0),
    ]