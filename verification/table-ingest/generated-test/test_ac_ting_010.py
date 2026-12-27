# hotdocs-criterion: sha256:cb3a296f366fc60580dba0390896be502764d5234ae2992b972ee5b8bcc38eaf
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


CSV_TEXT = "contract_id,value,owner\nALD-1,10000,Bo\nBRK-2,500,Cy\n"


def _setup(tmp_path):
    fp_records = _dependency("fp-records")
    csv_path = tmp_path / "forecast.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        f.write(CSV_TEXT)
    source = fp_records.source_from_dict({
        "source_id": "forecast.csv",
        "kind": "table",
        "path": str(csv_path),
        "content_hash": "0" * 64,
        "media_type": "text/csv",
        "meta": {},
    })
    tables = table_ingest.read_tables([source])
    profile = field(tables, "profiles")[0]
    assert list(field(profile, "primary_key")) == ["contract_id"]
    entity_name = field(profile, "name")
    model = fp_records.model_from_dict({
        "entity_types": [{
            "name": entity_name,
            "description": "",
            "primary_key": ["contract_id"],
            "fields": [
                {"name": "contract_id", "type": "string(16)", "nullable": False,
                 "description": "", "accepted_values": None},
                {"name": "value", "type": "integer", "nullable": True,
                 "description": "", "accepted_values": None},
                {"name": "owner", "type": "string(16)", "nullable": True,
                 "description": "", "accepted_values": None},
            ],
            "source_ids": ["forecast.csv"],
        }],
        "relationships": [],
    })
    entity_types = list(model.entity_types)
    return entity_types, tables, entity_name


def _corrections(entity_name, specs):
    out = []
    for correction_id, row_key, column, stated_value, value in specs:
        out.append({
            "correction_id": correction_id,
            "at": "2026-12-26T10:00:00Z",
            "action": "corrected",
            "actor": "person:ann",
            "note": "n",
            "verb": "source_wrong",
            "target": {
                "kind": "cell",
                "source_id": "forecast.csv",
                "table": entity_name,
                "row_key": row_key,
                "column": column,
                "stated_value": stated_value,
            },
            "value": value,
        })
    return out


def _outcomes(outcomes):
    return [
        {
            "correction_id": field(o, "correction_id"),
            "status": field(o, "status"),
            "reason": field(o, "reason"),
        }
        for o in outcomes
    ]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_corrected_cells_outcomes_and_rows(tmp_path):
    entity_types, tables, entity_name = _setup(tmp_path)
    corrections = _corrections(entity_name, [
        ("k1", "ALD-1", "contract_id", "ALD-1", "BRK-2"),
        ("k2", "ALD-1", "value", "10000", "to be agreed"),
        ("k3", "BRK-2", "owner", "Cy", "Jane Smith"),
        ("k4", "ALD-1", "owner", "Bo", "Alexandra Montgomery"),
        ("k5", "BRK-2", "value", "500", "1,000"),
    ])
    outcomes = []
    batches = table_ingest.table_batches(entity_types, tables, corrections=corrections, outcomes=outcomes)
    assert _outcomes(outcomes) == [
        {"correction_id": "k1", "status": "not_applied", "reason": "key_column"},
        {"correction_id": "k2", "status": "not_applied", "reason": "does not fit integer"},
        {"correction_id": "k3", "status": "applied", "reason": None},
        {"correction_id": "k4", "status": "not_applied", "reason": "does not fit string(16)"},
        {"correction_id": "k5", "status": "applied", "reason": None},
    ]
    assert len(batches) == 1
    assert _rows(batches[0]) == [["ALD-1", "10000", "Bo"], ["BRK-2", "1000", "Jane Smith"]]
    # The source's rows are never changed.
    source_rows = [list(r) for r in field(tables, "tables")[0]["rows"]]
    assert source_rows == [["ALD-1", "10000", "Bo"], ["BRK-2", "500", "Cy"]]


def test_differing_corrections_are_disputed(tmp_path):
    entity_types, tables, entity_name = _setup(tmp_path)
    corrections = _corrections(entity_name, [
        ("d1", "ALD-1", "value", "10000", "1000"),
        ("d2", "ALD-1", "value", "10000", "1200"),
    ])
    outcomes = []
    batches = table_ingest.table_batches(entity_types, tables, corrections=corrections, outcomes=outcomes)
    got = _outcomes(outcomes)
    assert [o["correction_id"] for o in got] == ["d1", "d2"]
    assert [o["status"] for o in got] == ["disputed", "disputed"]
    rows = _rows(batches[0])
    ald = next(r for r in rows if r[0] == "ALD-1")
    assert ald[1] == "10000"


def test_equal_values_are_not_disputed(tmp_path):
    entity_types, tables, entity_name = _setup(tmp_path)
    corrections = _corrections(entity_name, [
        ("e1", "BRK-2", "owner", "Cy", "Jane Smith"),
        ("e2", "BRK-2", "owner", "Cy", "jane  smith"),
    ])
    outcomes = []
    table_ingest.table_batches(entity_types, tables, corrections=corrections, outcomes=outcomes)
    got = _outcomes(outcomes)
    assert [o["correction_id"] for o in got] == ["e1", "e2"]
    assert all(o["status"] != "disputed" for o in got)


def test_integer_out_of_32_bits_does_not_fit(tmp_path):
    entity_types, tables, entity_name = _setup(tmp_path)
    corrections = _corrections(entity_name, [
        ("b1", "ALD-1", "value", "10000", "3000000000"),
    ])
    outcomes = []
    table_ingest.table_batches(entity_types, tables, corrections=corrections, outcomes=outcomes)
    got = _outcomes(outcomes)
    assert len(got) == 1
    assert got[0]["correction_id"] == "b1"
    assert got[0]["reason"] == "does not fit integer"