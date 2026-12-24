# hotdocs-criterion: sha256:3d75bb30ff327395a33ea3eb602c855e6f2257509559f68b516b7abbe86403ba
import hashlib
import importlib.util
import inspect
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


def _gen_dir():
    return next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _entity_types_for(tables, fp_records):
    result = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        pk = list(field(profile, "primary_key"))
        fields = []
        if not pk:
            fields.append(fp_records.Field(name=name + "_key", type="bigint", nullable=False))
        for col in field(profile, "columns"):
            fields.append(fp_records.Field(name=field(col, "name"), type="string"))
        result.append(
            fp_records.EntityType(
                name=name,
                primary_key=pk if pk else [name + "_key"],
                fields=fields,
            )
        )
    return result


def test_ac_ting_002_table_batches_surrogate_key_and_lazy_provenance(tmp_path):
    fp_records = _load_dependency("fp-records")
    repo_root = str(tmp_path)

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    csv_path = sources_dir / "events.csv"
    data = "what,who\n\nopen,Ada\nclose,\n".encode("utf-8")
    csv_path.write_bytes(data)

    source = fp_records.Source(
        source_id="sources/events.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/csv",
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