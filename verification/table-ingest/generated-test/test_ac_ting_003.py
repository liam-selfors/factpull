# hotdocs-criterion: sha256:b4b19173ecc546acb1c0e3da9ed3b609605bf6a9a05ff228f52919d3847641de
import hashlib
import importlib.util
import json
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


def _gen_candidates():
    candidates = []
    try:
        own = Path(table_ingest.__file__).resolve()
        for p in own.parents:
            if p.name == "gen":
                candidates.append(p)
            candidates.append(p / "gen")
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    candidates.append(cwd / "gen")
    for p in cwd.parents:
        candidates.append(p / "gen")
    return candidates


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        package = base / module_name / "__init__.py"
        if package.is_file():
            return package
    return None


def dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if path is None:
        assert existing is not None, "cannot locate dependency " + slug
        return existing
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def make_source(fp_records, tmp_path, file_name, text):
    sources = tmp_path / "sources"
    sources.mkdir(exist_ok=True)
    path = sources / file_name
    data = text.encode("utf-8")
    path.write_bytes(data)
    return fp_records.Source(
        source_id="sources/" + file_name,
        kind="tree",
        path=str(path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="application/json",
        meta={},
    )


def entity_types_for(fp_records, tables):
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


def batches_with_provenance(tmp_path, file_name, text):
    fp_records = dependency("fp-records")
    source = make_source(fp_records, tmp_path, file_name, text)
    tables = table_ingest.read_tables([source])
    entity_types = entity_types_for(fp_records, tables)
    batches = table_ingest.table_batches(entity_types, tables)
    out = {}
    for batch in batches:
        out[field(batch, "entity")] = list(field(batch, "provenance"))
    return out


def test_orders_items_provenance_pointer(tmp_path):
    text = json.dumps(
        {"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}
    )
    provenance = batches_with_provenance(tmp_path, "orders.json", text)
    assert "orders_items" in provenance
    matches = [
        r
        for r in provenance["orders_items"]
        if field(r, "entity_key") == "2"
        and field(r, "field") == "sku"
        and field(r, "location") == "pointer /data/0/items/1/sku"
        and field(r, "quote") == "B2"
    ]
    assert len(matches) == 1


def test_document_root_location(tmp_path):
    text = json.dumps({"title": "x", "tags": ["a", "b"]})
    provenance = batches_with_provenance(tmp_path, "three.json", text)
    assert "three" in provenance
    rows = provenance["three"]
    assert any(
        field(r, "field") == "three_id" and field(r, "location") == "document root"
        for r in rows
    )
    assert any(
        field(r, "field") == "title" and field(r, "location") == "pointer /title"
        for r in rows
    )
    for entity, entity_rows in provenance.items():
        for r in entity_rows:
            assert field(r, "location") != "pointer ", entity