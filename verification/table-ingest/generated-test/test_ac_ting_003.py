# hotdocs-criterion: sha256:14f056946f6c4d41867d2808b5432c0834410edd56a6e215feb579157301dd81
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


def _fp_records():
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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
        for col in field(profile, "columns"):
            fields.append(fp.Field(name=field(col, "name"), type="string"))
        result.append(
            fp.EntityType(
                name=name,
                fields=fields,
                primary_key=pk if pk else [name + "_key"],
            )
        )
    return result


def _batches_for(tmp_path, file_name, content):
    fp = _fp_records()
    repo_root = tmp_path / "repo"
    repo_root.mkdir(exist_ok=True)
    src_dir = tmp_path / "sources"
    src_dir.mkdir(exist_ok=True)
    file_path = src_dir / file_name
    file_path.write_text(content, encoding="utf-8")
    source = fp.Source(
        source_id="sources/" + file_name,
        kind="tree",
        path=str(file_path),
        content_hash="0" * 64,
        media_type="application/json",
    )
    tables = table_ingest.read_tables([source], repo_root=str(repo_root))
    entity_types = _entity_types(fp, tables)
    batches = table_ingest.table_batches(entity_types, tables, repo_root=str(repo_root))
    result = {}
    for batch in batches:
        result[field(batch, "entity")] = list(field(batch, "provenance"))
    return result


def test_orders_items_provenance_pointer(tmp_path):
    content = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    by_entity = _batches_for(tmp_path, "orders.json", content)
    assert "orders_items" in by_entity
    rows = by_entity["orders_items"]
    matches = [
        r for r in rows
        if field(r, "entity_key") == "2"
        and field(r, "field") == "sku"
        and field(r, "location") == "pointer /data/0/items/1/sku"
        and field(r, "quote") == "B2"
    ]
    assert len(matches) == 1, [
        (field(r, "entity_key"), field(r, "field"), field(r, "location"), field(r, "quote"))
        for r in rows
    ]


def test_document_root_location(tmp_path):
    content = '{"title": "x", "tags": ["a", "b"]}'
    by_entity = _batches_for(tmp_path, "three.json", content)
    assert "three" in by_entity
    rows = by_entity["three"]
    summary = [(field(r, "field"), field(r, "location")) for r in rows]
    assert ("three_id", "document root") in summary, summary
    assert ("title", "pointer /title") in summary, summary
    for entity, prov in by_entity.items():
        for r in prov:
            assert field(r, "location") != "pointer ", (entity, field(r, "field"))