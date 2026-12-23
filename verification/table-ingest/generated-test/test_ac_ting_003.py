# hotdocs-criterion: sha256:aabee67ea2d589e26f140440c8f3471aeab7f71076e7542659a35adeb633ca0d
import importlib.util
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


def _repo_root():
    return str(_gen_dir().parent)


def _fp_records():
    base = _gen_dir() / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _entity_types(fp, tables):
    result = []
    for profile in field(tables, "profiles"):
        name = field(profile, "name")
        pk = list(field(profile, "primary_key"))
        fields = []
        if not pk:
            fields.append(fp.Field(name=name + "_key", type="bigint"))
        for column in field(profile, "columns"):
            fields.append(fp.Field(name=field(column, "name"), type="string"))
        result.append(
            fp.EntityType(
                name=name,
                primary_key=pk if pk else [name + "_key"],
                fields=fields,
            )
        )
    return result


def _batches_for(tmp_path, file_name, text):
    fp = _fp_records()
    repo_root = _repo_root()
    path = tmp_path / file_name
    path.write_text(text, encoding="utf-8")
    source = fp.Source(
        source_id="sources/" + file_name,
        kind="tree",
        path=str(path),
        content_hash="0" * 64,
    )
    tables = table_ingest.read_tables([source], repo_root=repo_root)
    entity_types = _entity_types(fp, tables)
    batches = table_ingest.table_batches(entity_types, tables, repo_root=repo_root)
    collected = []
    for batch in batches:
        rows = list(field(batch, "provenance"))
        collected.append((field(batch, "entity"), rows))
    return collected


def _prov(batches, entity):
    matches = [rows for name, rows in batches if name == entity]
    assert len(matches) == 1, [name for name, _ in batches]
    return matches[0]


def test_tree_child_table_provenance_pointer(tmp_path):
    text = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    batches = _batches_for(tmp_path, "orders.json", text)
    rows = _prov(batches, "orders_items")
    found = [
        r
        for r in rows
        if field(r, "entity_key") == "2"
        and field(r, "field") == "sku"
        and field(r, "location") == "pointer /data/0/items/1/sku"
        and field(r, "quote") == "B2"
    ]
    assert len(found) == 1, [
        (field(r, "entity_key"), field(r, "field"), field(r, "location"), field(r, "quote"))
        for r in rows
    ]


def test_tree_document_root_location(tmp_path):
    text = '{"title": "x", "tags": ["a", "b"]}'
    batches = _batches_for(tmp_path, "three.json", text)
    rows = _prov(batches, "three")
    pairs = [(field(r, "field"), field(r, "location")) for r in rows]
    assert ("three_id", "document root") in pairs, pairs
    assert ("title", "pointer /title") in pairs, pairs
    for _, batch_rows in batches:
        for r in batch_rows:
            assert field(r, "location") != "pointer "