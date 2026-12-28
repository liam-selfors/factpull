# hotdocs-criterion: sha256:f82b630b5ab33e36196e6c7959cb37cb7ac7b6ce2da418bf7fe284414389c52c
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


CORRECT_USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def expected_correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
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
            "('contracts', 'ALD-1', 'value', 'forecast.xlsx', 'row 2, column value of sheet Sheet1', '10000', 1.0), "
            "('notes', '1', 'text', 'notes.csv', 'line 2, column text', 'hi', 1.0)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no BIGINT, "
            "output_digest VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, "
            "sent_at TIMESTAMPTZ, text VARCHAR)"
        )
    finally:
        con.close()
    return str(w)


def ledger_records(w):
    path = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


class Asker:
    def __init__(self):
        self.calls = []

    def __call__(self, question):
        self.calls.append(question)
        return "1"


def test_cell_correction_recorded(workspace, capsys):
    w = workspace
    ask = Asker()
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", w],
        now="2026-12-26T10:00:00Z",
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert ask.calls == []
    records = ledger_records(w)
    assert len(records) == 1
    rec = records[0]
    expected_target = {
        "kind": "cell",
        "source_id": "forecast.xlsx",
        "table": "contracts",
        "row_key": "ALD-1",
        "column": "value",
        "stated_value": "10000",
    }
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == expected_target
    assert rec["action"] == "corrected"
    assert rec["at"] == "2026-12-26T10:00:00Z"
    assert rec["note"] == "per invoice"
    cid = rec["correction_id"]
    assert cid == expected_correction_id(expected_target, "source_wrong", "1000", rec["actor"])
    assert out == (
        "Recorded source_wrong " + cid
        + ": contracts ALD-1 value (10000) now reads 1000. The next build applies it.\n"
    )


def test_cell_not_found(workspace, capsys):
    w = workspace
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", w],
        ask=Asker(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert out == ""
    assert ledger_records(w) == []


def test_cell_table_without_key_column(workspace, capsys):
    w = workspace
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", w],
        ask=Asker(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == (
        "factpull: notes has no key column, so its rows have no lasting name; "
        "correct a table with a key column\n"
    )
    assert out == ""
    assert ledger_records(w) == []


def test_cell_with_misread_is_usage_error(workspace, capsys):
    w = workspace
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", w],
        ask=Asker(),
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == CORRECT_USAGE
    assert out == ""
    assert ledger_records(w) == []


def test_missing_fact_recorded(workspace, capsys):
    w = workspace
    ask = Asker()
    rc = discrepancy_task.main(
        [
            "correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
            "--workspace", w,
        ],
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert ask.calls == []
    records = ledger_records(w)
    assert len(records) == 1
    rec = records[0]
    expected_target = {
        "kind": "missing",
        "source_id": "a.eml",
        "message_id": None,
        "quote": "and 1,500 for phase two",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "phase_two_value",
    }
    assert rec["verb"] == "missing"
    assert rec["value"] == "1500"
    assert rec["target"] == expected_target
    assert rec["action"] == "corrected"
    cid = rec["correction_id"]
    assert cid == expected_correction_id(expected_target, "missing", "1500", rec["actor"])
    assert out == (
        "Recorded missing " + cid
        + ': a.eml "and 1,500 for phase two" now reads 1500. The next build applies it.\n'
    )


def test_withdraw_unknown(workspace, capsys):
    w = workspace
    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", w],
        ask=Asker(),
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no correction nope in force\n"
    assert out == ""
    assert ledger_records(w) == []