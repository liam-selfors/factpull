# hotdocs-criterion: sha256:5f596a73fc9402294398f76b221d928895b7773ef5c07a535db3ad6ac92c1a51
import hashlib
import importlib.util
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _fp_records():
    path, module_name = _dep_path("fp-records")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _entity_types_for(tables, fp):
    result = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        pk = list(field(profile, "primary_key"))
        fields = []
        if not pk:
            fields.append(fp.Field(name=name + "_key", type="bigint"))
        for col in field(profile, "columns"):
            fields.append(fp.Field(name=field(col, "name"), type="string"))
        primary_key = pk if pk else [name + "_key"]
        result.append(fp.EntityType(name=name, fields=fields, primary_key=primary_key))
    return result


def test_ac_ting_002_surrogate_key_rows_and_lazy_provenance(tmp_path):
    repo_root = str(tmp_path)
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    csv_path = sources_dir / "events.csv"
    data = b"what,who\n\nopen,Ada\nclose,\n"
    csv_path.write_bytes(data)

    fp = _fp_records()
    source = fp.Source(
        source_id="sources/events.csv",
        kind="table",
        path=str(csv_path.resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/csv",
    )

    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types_for(tables, fp)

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