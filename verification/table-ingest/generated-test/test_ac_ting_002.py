# hotdocs-criterion: sha256:77018df4735cdc701926e4b500b311aa097d637cb2b3eb634ea81c7eda1d6a00
import importlib.util
import inspect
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


def _fp_records():
    base = _gen_dir() / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def _entity_types_for(tables, fp_records):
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


def test_ac_ting_002_surrogate_key_rows_and_lazy_provenance(tmp_path):
    repo_root = str(_gen_dir().parent)
    fp_records = _fp_records()

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    csv_path = sources_dir / "events.csv"
    csv_path.write_bytes("what,who\n\nopen,Ada\nclose,\n".encode("utf-8"))

    source = fp_records.Source(
        source_id="sources/events.csv",
        kind="table",
        path=str(csv_path.resolve()),
        content_hash="0" * 64,
        media_type="text/csv",
        meta={},
    )

    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types_for(tables, fp_records)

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
    assert inspect.isgenerator(provenance)

    rows = list(provenance)
    assert len(rows) == 3
    got = [
        (
            field(r, "entity"),
            field(r, "entity_key"),
            field(r, "field"),
            field(r, "source_id"),
            field(r, "location"),
            field(r, "quote"),
            field(r, "confidence"),
        )
        for r in rows
    ]
    assert got == [
        ("events", "1", "what", "sources/events.csv", "line 3, column what", "open", 1.0),
        ("events", "1", "who", "sources/events.csv", "line 3, column who", "Ada", 1.0),
        ("events", "2", "what", "sources/events.csv", "line 4, column what", "close", 1.0),
    ]