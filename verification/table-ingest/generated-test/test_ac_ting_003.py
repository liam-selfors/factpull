# hotdocs-criterion: sha256:dccc27eb0a07ff5dcbd2569d5beb5e897440faf2820f4362d06037810550412a
import hashlib
import importlib.util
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
    for p in Path(table_ingest.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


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


def _source(fp, tmp_path, name, text):
    d = tmp_path / "sources"
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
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


def _batches(tmp_path, name, text):
    fp = _fp_records()
    src = _source(fp, tmp_path, name, text)
    tables = table_ingest.read_tables([src], repo_root=str(tmp_path))
    ets = _entity_types(fp, tables)
    batches = table_ingest.table_batches(ets, tables, repo_root=str(tmp_path))
    out = {}
    for b in batches:
        out[field(b, "entity")] = [
            p for p in field(b, "provenance")
        ]
    return out


def test_orders_items_provenance_pointer(tmp_path):
    text = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    prov = _batches(tmp_path, "orders.json", text)
    assert "orders_items" in prov
    matches = [
        p
        for p in prov["orders_items"]
        if field(p, "entity_key") == "2"
        and field(p, "field") == "sku"
        and field(p, "location") == "pointer /data/0/items/1/sku"
        and field(p, "quote") == "B2"
    ]
    assert len(matches) >= 1
    assert field(matches[0], "entity") == "orders_items"
    assert field(matches[0], "source_id") == "sources/orders.json"


def test_three_document_root_and_pointer(tmp_path):
    text = '{"title": "x", "tags": ["a", "b"]}'
    prov = _batches(tmp_path, "three.json", text)
    assert "three" in prov
    rows = prov["three"]
    assert any(
        field(p, "field") == "three_id" and field(p, "location") == "document root"
        for p in rows
    )
    assert any(
        field(p, "field") == "title" and field(p, "location") == "pointer /title"
        for p in rows
    )
    for entity, plist in prov.items():
        for p in plist:
            assert field(p, "location") != "pointer ", entity