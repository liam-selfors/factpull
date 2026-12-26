# hotdocs-criterion: sha256:18255837e1a856790175be7d903d93aab24405c37a5ae23e3b156ef13d498fa4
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
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


AT = "2026-12-26T10:00:00Z"


def _correction(entity_name, correction_id="x1", actor="person:liam", value="1000"):
    return {
        "correction_id": correction_id,
        "at": AT,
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


def _setup(tmp_path, sub, text):
    fp = _fp_records()
    d = tmp_path / sub
    d.mkdir()
    p = d / "forecast.csv"
    p.write_text(text, encoding="utf-8")
    src = fp.Source(
        source_id="forecast.csv",
        kind="table",
        path=str(p.resolve()),
        content_hash="0" * 64,
        media_type="text/csv",
        meta={},
    )
    repo_root = str(d)
    tables = table_ingest.read_tables([src], repo_root=repo_root)
    profile = field(tables, "profiles")[0]
    assert list(field(profile, "primary_key")) == ["contract_id"]
    name = field(profile, "name")
    cols = field(profile, "columns")
    fields = []
    for c in cols:
        fields.append(
            fp.Field(
                name=field(c, "name"),
                type=field(c, "type"),
                nullable=bool(field(c, "nullable")),
                description="",
                accepted_values=None,
            )
        )
    et = fp.EntityType(
        name=name,
        description="",
        primary_key=["contract_id"],
        fields=fields,
        source_ids=["forecast.csv"],
    )
    return tables, et, name, repo_root


def _run(tables, et, corrections, repo_root):
    outcomes = []
    batches = table_ingest.table_batches(
        [et], tables, corrections=corrections, outcomes=outcomes, repo_root=repo_root
    )
    assert len(batches) == 1
    return batches[0], outcomes


def _cell(batch, key, col):
    columns = list(field(batch, "columns"))
    ki = columns.index("contract_id")
    ci = columns.index(col)
    for row in field(batch, "rows"):
        if row[ki] == key:
            return row[ci]
    raise AssertionError("no row " + key)


def _norm_outcomes(outcomes):
    return [
        {
            "correction_id": field(o, "correction_id"),
            "status": field(o, "status"),
            "reason": field(o, "reason"),
        }
        for o in outcomes
    ]


def _source_rows(tables):
    return [list(r) for r in field(tables, "tables")[0]["rows"]]


def test_applied(tmp_path):
    tables, et, name, repo_root = _setup(tmp_path, "a", "contract_id,value\nALD-1,10000\nBRK-2,500\n")
    batch, outcomes = _run(tables, et, [_correction(name)], repo_root)
    assert _cell(batch, "ALD-1", "value") == "1000"
    assert _cell(batch, "BRK-2", "value") == "500"
    assert _source_rows(tables) == [["ALD-1", "10000"], ["BRK-2", "500"]]
    prov = [
        r
        for r in field(batch, "provenance")
        if field(r, "entity_key") == "ALD-1" and field(r, "field") == "value"
    ]
    assert len(prov) == 1
    assert field(prov[0], "quote") == "10000"
    assert field(prov[0], "location") == (
        "line 2, column value; corrected x1 by person:liam at 2026-12-26T10:00:00Z"
    )
    assert _norm_outcomes(outcomes) == [
        {"correction_id": "x1", "status": "applied", "reason": None}
    ]
    assert _source_rows(tables) == [["ALD-1", "10000"], ["BRK-2", "500"]]


def test_source_now_agrees(tmp_path):
    tables, et, name, repo_root = _setup(tmp_path, "b", "contract_id,value\nALD-1,1000\n")
    batch, outcomes = _run(tables, et, [_correction(name)], repo_root)
    assert _norm_outcomes(outcomes) == [
        {"correction_id": "x1", "status": "not_applied", "reason": "source_now_agrees"}
    ]
    assert _cell(batch, "ALD-1", "value") == "1000"


def test_source_now_states(tmp_path):
    tables, et, name, repo_root = _setup(tmp_path, "c", "contract_id,value\nALD-1,12000\n")
    batch, outcomes = _run(tables, et, [_correction(name)], repo_root)
    norm = _norm_outcomes(outcomes)
    assert len(norm) == 1
    assert norm[0]["correction_id"] == "x1"
    assert norm[0]["status"] == "not_applied"
    assert norm[0]["reason"] == "source_now_states 12000"
    assert _cell(batch, "ALD-1", "value") == "12000"


def test_statement_gone(tmp_path):
    tables, et, name, repo_root = _setup(tmp_path, "d", "contract_id,value\nBRK-2,500\n")
    batch, outcomes = _run(tables, et, [_correction(name)], repo_root)
    assert _norm_outcomes(outcomes) == [
        {"correction_id": "x1", "status": "not_applied", "reason": "statement_gone"}
    ]
    assert [list(r) for r in field(batch, "rows")] == [["BRK-2", "500"]]
    assert _source_rows(tables) == [["BRK-2", "500"]]


def test_disputed(tmp_path):
    tables, et, name, repo_root = _setup(tmp_path, "e", "contract_id,value\nALD-1,10000\nBRK-2,500\n")
    c = _correction(name)
    d = _correction(name, correction_id="x2", actor="person:bo", value="1200")
    batch, outcomes = _run(tables, et, [c, d], repo_root)
    assert _cell(batch, "ALD-1", "value") == "10000"
    assert _cell(batch, "BRK-2", "value") == "500"
    assert _norm_outcomes(outcomes) == [
        {"correction_id": "x1", "status": "disputed", "reason": None},
        {"correction_id": "x2", "status": "disputed", "reason": None},
    ]
    assert _source_rows(tables) == [["ALD-1", "10000"], ["BRK-2", "500"]]