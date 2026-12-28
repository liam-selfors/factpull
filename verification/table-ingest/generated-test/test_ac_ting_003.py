# hotdocs-criterion: sha256:954a5622bc77ba3644be36c53aa88b3297c36d66dce0c8dc0fdabe98f1ecb7c4
import hashlib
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
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "fp_records")


def _source(fp, tmp_path, name, text):
    p = tmp_path / "sources" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(p.read_bytes()).hexdigest()
    return fp.Source(
        source_id="sources/" + name,
        kind="tree",
        path=str(p),
        content_hash=digest,
    )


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


def _batches_with_provenance(batches):
    out = []
    for b in batches:
        out.append((field(b, "entity"), list(field(b, "provenance"))))
    return out


def test_ac_ting_003_orders_items_provenance(tmp_path):
    fp = _fp_records()
    repo_root = str(tmp_path)
    src = _source(
        fp,
        tmp_path,
        "orders.json",
        "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}",
    )
    tables = table_ingest.read_tables([src], repo_root=repo_root)
    types = _entity_types(fp, tables)
    batches = table_ingest.table_batches(types, tables, repo_root=repo_root)
    pairs = _batches_with_provenance(batches)
    items = [prov for entity, prov in pairs if entity == "orders_items"]
    assert len(items) == 1, [e for e, _ in pairs]
    matching = [
        r
        for r in items[0]
        if field(r, "entity_key") == "2"
        and field(r, "field") == "sku"
        and field(r, "location") == "pointer /data/0/items/1/sku"
        and field(r, "quote") == "B2"
    ]
    assert matching, [
        (field(r, "entity_key"), field(r, "field"), field(r, "location"), field(r, "quote"))
        for r in items[0]
    ]


def test_ac_ting_003_document_root_location(tmp_path):
    fp = _fp_records()
    repo_root = str(tmp_path)
    src = _source(fp, tmp_path, "three.json", "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}")
    tables = table_ingest.read_tables([src], repo_root=repo_root)
    types = _entity_types(fp, tables)
    batches = table_ingest.table_batches(types, tables, repo_root=repo_root)
    pairs = _batches_with_provenance(batches)
    three = [prov for entity, prov in pairs if entity == "three"]
    assert len(three) == 1, [e for e, _ in pairs]
    rows = three[0]
    summary = [(field(r, "field"), field(r, "location")) for r in rows]
    assert ("three_id", "document root") in summary, summary
    assert ("title", "pointer /title") in summary, summary
    for entity, prov in pairs:
        for r in prov:
            assert field(r, "location") != "pointer ", (entity, field(r, "field"))