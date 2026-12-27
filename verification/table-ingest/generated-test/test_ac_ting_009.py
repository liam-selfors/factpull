# hotdocs-criterion: sha256:5ee2e5963e28a4bd31b991ec48f34de26441d91a97581db16412c408cddb5290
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


def _fp_records():
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def _setup(tmp_path, content):
    repo_root = tmp_path
    path = repo_root / "forecast.csv"
    data = content.encode("utf-8")
    path.write_bytes(data)
    fp = _fp_records()
    source = fp.source_from_dict({
        "source_id": "forecast.csv",
        "kind": "table",
        "path": str(path),
        "content_hash": hashlib.sha256(data).hexdigest(),
        "media_type": "text/csv",
        "meta": {},
    })
    tables = table_ingest.read_tables([source], repo_root=str(repo_root))
    profiles = field(tables, "profiles")
    assert len(profiles) == 1
    profile = profiles[0]
    assert list(field(profile, "primary_key")) == ["contract_id"]
    entity_name = field(profile, "name")
    fields = []
    for col in field(profile, "columns"):
        fields.append({
            "name": field(col, "name"),
            "type": field(col, "type"),
            "nullable": bool(field(col, "nullable")),
            "description": "",
            "accepted_values": None,
        })
    model = fp.model_from_dict({
        "entity_types": [{
            "name": entity_name,
            "description": "",
            "primary_key": ["contract_id"],
            "fields": fields,
            "source_ids": ["forecast.csv"],
        }],
        "relationships": [],
    })
    entity_types = list(field(model, "entity_types"))
    return repo_root, tables, entity_types, entity_name


def _correction(entity_name, correction_id="x1", actor="person:liam", value="1000"):
    return {
        "correction_id": correction_id,
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": actor,
        "note": None,
        "verb": "source_wrong",
        "target": {
            "kind": "cell",
            "source_id": "forecast.csv",
            "table": entity_name,
            "row_key": "ALD-1",
            "column": "value",
            "stated_value": "10000",
        },
        "value": value,
    }


def _outcomes(o):
    return [
        {
            "correction_id": field(x, "correction_id"),
            "status": field(x, "status"),
            "reason": field(x, "reason"),
        }
        for x in o
    ]


def _run(repo_root, tables, entity_types, corrections):
    outcomes = []
    batches = table_ingest.table_batches(
        entity_types, tables, corrections=corrections, outcomes=outcomes,
        repo_root=str(repo_root))
    assert len(batches) == 1
    batch = batches[0]
    rows = [list(r) for r in field(batch, "rows")]
    prov = list(field(batch, "provenance"))
    return rows, prov, outcomes


def _value_index(batch_columns):
    return list(batch_columns).index("value")


def _prov_for(prov, key, fname):
    found = [p for p in prov if field(p, "entity_key") == key and field(p, "field") == fname]
    assert len(found) == 1
    return found[0]


def test_correction_applied(tmp_path):
    repo_root, tables, entity_types, name = _setup(
        tmp_path, "contract_id,value\nALD-1,10000\nBRK-2,500\n")
    c = _correction(name)
    rows, prov, outcomes = _run(repo_root, tables, entity_types, [c])
    by_key = {r[0]: r for r in rows}
    assert by_key["ALD-1"] == ["ALD-1", "1000"]
    assert by_key["BRK-2"] == ["BRK-2", "500"]
    source_rows = [list(r) for r in field(tables, "tables")[0]["rows"]]
    assert source_rows == [["ALD-1", "10000"], ["BRK-2", "500"]]
    p = _prov_for(prov, "ALD-1", "value")
    assert field(p, "quote") == "10000"
    assert field(p, "location") == (
        "line 2, column value; corrected x1 by person:liam at 2026-12-26T10:00:00Z")
    pb = _prov_for(prov, "BRK-2", "value")
    assert field(pb, "location") == "line 3, column value"
    assert field(pb, "quote") == "500"
    assert _outcomes(outcomes) == [
        {"correction_id": "x1", "status": "applied", "reason": None}]


def test_source_now_agrees(tmp_path):
    repo_root, tables, entity_types, name = _setup(
        tmp_path, "contract_id,value\nALD-1,1000\n")
    rows, prov, outcomes = _run(repo_root, tables, entity_types, [_correction(name)])
    assert rows == [["ALD-1", "1000"]]
    assert _outcomes(outcomes) == [
        {"correction_id": "x1", "status": "not_applied", "reason": "source_now_agrees"}]


def test_source_now_states(tmp_path):
    repo_root, tables, entity_types, name = _setup(
        tmp_path, "contract_id,value\nALD-1,12000\n")
    rows, prov, outcomes = _run(repo_root, tables, entity_types, [_correction(name)])
    assert rows == [["ALD-1", "12000"]]
    p = _prov_for(prov, "ALD-1", "value")
    assert field(p, "quote") == "12000"
    assert field(p, "location") == "line 2, column value"
    out = _outcomes(outcomes)
    assert len(out) == 1
    assert out[0]["correction_id"] == "x1"
    assert out[0]["status"] == "not_applied"
    assert out[0]["reason"] == "source_now_states 12000"


def test_statement_gone(tmp_path):
    repo_root, tables, entity_types, name = _setup(
        tmp_path, "contract_id,value\nBRK-2,500\n")
    rows, prov, outcomes = _run(repo_root, tables, entity_types, [_correction(name)])
    assert rows == [["BRK-2", "500"]]
    assert [list(r) for r in field(tables, "tables")[0]["rows"]] == [["BRK-2", "500"]]
    for p in prov:
        assert ";" not in field(p, "location")
    out = _outcomes(outcomes)
    assert len(out) == 1
    assert out[0]["correction_id"] == "x1"
    assert out[0]["status"] == "not_applied"
    assert out[0]["reason"] == "statement_gone"


def test_disputed(tmp_path):
    repo_root, tables, entity_types, name = _setup(
        tmp_path, "contract_id,value\nALD-1,10000\nBRK-2,500\n")
    c = _correction(name)
    d = _correction(name, correction_id="x2", actor="person:bo", value="1200")
    rows, prov, outcomes = _run(repo_root, tables, entity_types, [c, d])
    by_key = {r[0]: r for r in rows}
    assert by_key["ALD-1"] == ["ALD-1", "10000"]
    assert by_key["BRK-2"] == ["BRK-2", "500"]
    p = _prov_for(prov, "ALD-1", "value")
    assert field(p, "location") == "line 2, column value"
    assert field(p, "quote") == "10000"
    assert _outcomes(outcomes) == [
        {"correction_id": "x1", "status": "disputed", "reason": None},
        {"correction_id": "x2", "status": "disputed", "reason": None},
    ]