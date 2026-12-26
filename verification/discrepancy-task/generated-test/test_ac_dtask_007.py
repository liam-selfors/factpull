# hotdocs-criterion: sha256:c73d82304c2070ff76e85222036e9b230dd5d51f651637141578feffeecead37
import json
import os
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    for p in Path(discrepancy_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _build_workspace(base):
    w = base / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute("CREATE TABLE main.contracts (contract_id VARCHAR, value VARCHAR)")
        con.execute("INSERT INTO main.contracts VALUES ('ALD-1', '10000')")
        con.execute("CREATE TABLE main.notes (notes_key BIGINT, text VARCHAR)")
        con.execute("INSERT INTO main.notes VALUES (1, 'hi')")
        con.execute(
            "CREATE TABLE main.factpull_provenance (entity VARCHAR, entity_key VARCHAR, field VARCHAR, "
            "source_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES "
            "('contracts', 'ALD-1', 'value', 'forecast.xlsx', 'row 2, column value of sheet Sheet1', '10000', 1.0)"
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES "
            "('notes', '1', 'text', 'notes.csv', 'line 2, column text', 'hi', 1.0)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, source_id VARCHAR, "
            "pass_no INTEGER, claim_id VARCHAR, claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, attribute VARCHAR, value VARCHAR, value_type VARCHAR, "
            "target_type VARCHAR, target_name VARCHAR, relation VARCHAR, quote VARCHAR, "
            "location VARCHAR, confidence DOUBLE, message_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, started_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, "
            "sent_at VARCHAR)"
        )
    finally:
        con.close()
    return w


def _records(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


@pytest.fixture
def ws(tmp_path):
    return _build_workspace(tmp_path)


def test_cell_correction_recorded_without_asking(ws, capsys):
    asked = []

    def ask(question):
        asked.append(question)
        return "1"

    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice",
         "--workspace", str(ws)],
        repo_root=_repo_root(), now="2026-12-26T10:00:00Z", ask=ask,
    )
    capsys.readouterr()
    assert rc == 0
    assert asked == []
    recs = _records(ws)
    assert len(recs) == 1
    rec = recs[-1]
    assert field(rec, "action") == "corrected"
    assert field(rec, "verb") == "source_wrong"
    assert field(rec, "value") == "1000"
    assert field(rec, "at") == "2026-12-26T10:00:00Z"
    assert field(rec, "target") == {
        "kind": "cell",
        "source_id": "forecast.xlsx",
        "table": "contracts",
        "row_key": "ALD-1",
        "column": "value",
        "stated_value": "10000",
    }


def test_cell_not_found(ws, capsys):
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", str(ws)],
        repo_root=_repo_root(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert out == ""
    assert _records(ws) == []


def test_cell_table_without_key_column(ws, capsys):
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", str(ws)],
        repo_root=_repo_root(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == (
        "factpull: notes has no key column, so its rows have no lasting name; "
        "correct a table with a key column\n"
    )
    assert out == ""
    assert _records(ws) == []


def test_cell_with_misread_is_usage_error(ws, capsys):
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x",
         "--workspace", str(ws)],
        repo_root=_repo_root(),
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == USAGE
    assert out == ""
    assert _records(ws) == []


def test_missing_fact_recorded(ws, capsys):
    rc = discrepancy_task.main(
        ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
         "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
         "--workspace", str(ws)],
        repo_root=_repo_root(),
    )
    capsys.readouterr()
    assert rc == 0
    recs = _records(ws)
    assert len(recs) == 1
    rec = recs[-1]
    assert field(rec, "action") == "corrected"
    assert field(rec, "verb") == "missing"
    assert field(rec, "value") == "1500"
    assert field(rec, "target") == {
        "kind": "missing",
        "source_id": "a.eml",
        "message_id": None,
        "quote": "and 1,500 for phase two",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "phase_two_value",
    }


def test_withdraw_unknown(ws, capsys):
    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", str(ws)],
        repo_root=_repo_root(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no correction nope in force\n"
    assert out == ""
    assert _records(ws) == []


def test_full_sequence(ws, capsys):
    root = _repo_root()
    asked = []

    def ask(question):
        asked.append(question)
        return "1"

    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice",
         "--workspace", str(ws)],
        repo_root=root, now="2026-12-26T10:00:00Z", ask=ask,
    )
    capsys.readouterr()
    assert rc == 0 and asked == []
    assert len(_records(ws)) == 1

    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", str(ws)],
        repo_root=root,
    )
    _, err = capsys.readouterr()
    assert rc == 1 and err == "factpull: no cell value in row ALD-9 of contracts\n"

    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", str(ws)],
        repo_root=root,
    )
    _, err = capsys.readouterr()
    assert rc == 1
    assert err == (
        "factpull: notes has no key column, so its rows have no lasting name; "
        "correct a table with a key column\n"
    )

    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x",
         "--workspace", str(ws)],
        repo_root=root,
    )
    _, err = capsys.readouterr()
    assert rc == 3 and err == USAGE
    assert len(_records(ws)) == 1

    rc = discrepancy_task.main(
        ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
         "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
         "--workspace", str(ws)],
        repo_root=root,
    )
    capsys.readouterr()
    assert rc == 0
    recs = _records(ws)
    assert len(recs) == 2
    assert field(recs[-1], "verb") == "missing"
    assert field(recs[-1], "value") == "1500"

    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", str(ws)],
        repo_root=root,
    )
    _, err = capsys.readouterr()
    assert rc == 1 and err == "factpull: no correction nope in force\n"
    assert len(_records(ws)) == 2