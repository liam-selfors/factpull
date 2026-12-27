# hotdocs-criterion: sha256:f59c818df0bcc0d924eb0857b4185f5dda0b23fce2df748385b4662e0a2fd879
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
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def test_ac_ting_002_table_batches_surrogate_key_rows_and_lazy_provenance(tmp_path):
    gen = _gen_dir()
    repo_root = str(gen.parent)
    fp_records = _load_dependency("fp-records")

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    csv_path = sources_dir / "events.csv"
    csv_path.write_bytes("what,who\n\nopen,Ada\nclose,\n".encode("utf-8"))

    source = fp_records.Source(
        source_id="sources/events.csv",
        kind="table",
        path=str(csv_path),
        content_hash="0" * 64,
        media_type="text/csv",
    )

    tables = table_ingest.read_tables([source], repo_root=repo_root)

    entity_types = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        primary_key = list(field(profile, "primary_key"))
        fields = []
        if not primary_key:
            fields.append(fp_records.Field(name=name + "_key", type="bigint"))
        for column in field(profile, "columns"):
            fields.append(fp_records.Field(name=field(column, "name"), type="string"))
        entity_types.append(
            fp_records.EntityType(
                name=name,
                fields=fields,
                primary_key=primary_key if primary_key else [name + "_key"],
            )
        )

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