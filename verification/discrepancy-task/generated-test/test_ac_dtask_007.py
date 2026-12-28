# hotdocs-criterion: sha256:80390532254dc6201c859acd8d62c2e292211a78b34402461abec1a40d90aaf8
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def expected_correction_id(target, verb, value, actor):
    payload = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def read_records(ledger_dir):
    path = os.path.join(ledger_dir, "corrections.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        '[output]\ntarget = "duckdb"\nduckdb_path = "factpull.duckdb"\n', encoding="utf-8"
    )
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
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
            "INSERT INTO main.factpull_provenance VALUES (?, ?, ?, ?, ?, ?, ?)",
            ["contracts", "ALD-1", "value", "forecast.xlsx", "row 2, column value of sheet Sheet1", "10000", 1.0],
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES (?, ?, ?, ?, ?, ?, ?)",
            ["notes", "1", "text", "notes.csv", "line 2, column text", "hi", 1.0],
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "started_at TIMESTAMP, content_hash VARCHAR)"
        )
        con.execute("CREATE TABLE main.conversation (conversation_id VARCHAR, source_id VARCHAR)")
        con.execute("INSERT INTO main.conversation VALUES ('c1', 'a.eml')")
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sender VARCHAR, "
            "sent_at VARCHAR, text VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.message VALUES (?, ?, ?, ?, ?)",
            ["m1", "c1", "ann", "2026-01-05", "Alder costs 1,000 and 1,500 for phase two."],
        )
    finally:
        con.close()
    return str(w), str(ledger)


def test_ac_dtask_007_correct_cells_missing_and_withdraw(workspace, capsys):
    w, ledger = workspace
    asked = []

    def ask(question):
        asked.append(question)
        return "1"

    actor = discrepancy_task.default_actor()

    # 1. A cell correction: always source_wrong, never asks.
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", w],
        now=NOW,
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert asked == []
    records = read_records(ledger)
    assert len(records) == 1
    rec = records[0]
    cell_target = {
        "kind": "cell",
        "source_id": "forecast.xlsx",
        "table": "contracts",
        "row_key": "ALD-1",
        "column": "value",
        "stated_value": "10000",
    }
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == cell_target
    assert rec["action"] == "corrected"
    assert rec["at"] == NOW
    assert rec["actor"] == actor
    assert rec["note"] == "per invoice"
    cid = expected_correction_id(cell_target, "source_wrong", "1000", actor)
    assert rec["correction_id"] == cid
    assert out.out == (
        "Recorded source_wrong " + cid + ": contracts ALD-1 value (10000) now reads 1000. "
        "The next build applies it.\n"
    )

    # 2. No such cell.
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", w],
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert len(read_records(ledger)) == 1

    # 3. A table without a key column.
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", w],
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == (
        "factpull: notes has no key column, so its rows have no lasting name; "
        "correct a table with a key column\n"
    )
    assert len(read_records(ledger)) == 1

    # 4. --cell with --misread.
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", w],
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == (
        "factpull: a table cell is corrected as wrong in the source: "
        "factpull correct --cell TABLE KEY COLUMN VALUE --note NOTE\n"
    )
    assert len(read_records(ledger)) == 1

    # 5. A missing fact.
    rc = discrepancy_task.main(
        [
            "correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
            "--workspace", w,
        ],
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger)
    assert len(records) == 2
    mrec = records[-1]
    missing_target = {
        "kind": "missing",
        "source_id": "a.eml",
        "message_id": None,
        "quote": "and 1,500 for phase two",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "phase_two_value",
    }
    assert mrec["verb"] == "missing"
    assert mrec["value"] == "1500"
    assert mrec["target"] == missing_target
    assert mrec["action"] == "corrected"
    assert mrec["actor"] == actor
    assert mrec["note"] == "missed"
    mid = expected_correction_id(missing_target, "missing", "1500", actor)
    assert mrec["correction_id"] == mid
    assert out.out == (
        "Recorded missing " + mid + ': a.eml "and 1,500 for phase two" now reads 1500. '
        "The next build applies it.\n"
    )

    # 6. Withdrawing an unknown correction.
    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", w],
        ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no correction nope in force\n"
    assert len(read_records(ledger)) == 2
    assert asked == []