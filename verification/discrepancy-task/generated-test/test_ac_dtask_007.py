# hotdocs-criterion: sha256:9d717d02be746d8a15959aa62b75bd202ee18040060862ba8cb6c497108673fd
import hashlib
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


def _correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db = str(w / "factpull.duckdb")
    con = duckdb.connect(db)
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
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model VARCHAR, prompt_version VARCHAR, pass_no BIGINT, started_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, "
            "sent_at TIMESTAMP, body VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()
    return w


def _records(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ac_dtask_007_correct_cells_missing_and_withdraw(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    ws = str(w)
    root = _repo_root()
    asked = []

    def ask(question):
        asked.append(question)
        return "1"

    actor = discrepancy_task.default_actor()

    # Cell correction
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", ws],
        repo_root=root, now="2026-12-26T10:00:00Z", ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert asked == []
    recs = _records(w)
    assert len(recs) == 1
    rec = recs[-1]
    target = {"kind": "cell", "source_id": "forecast.xlsx", "table": "contracts", "row_key": "ALD-1",
              "column": "value", "stated_value": "10000"}
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == target
    assert rec["action"] == "corrected"
    cid = rec["correction_id"]
    assert cid == _correction_id(target, "source_wrong", "1000", actor)
    assert out.out == ("Recorded source_wrong " + cid + ": contracts ALD-1 value (10000) now reads 1000. "
                       "The next build applies it.\n")

    # Unknown row
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", ws],
        repo_root=root, ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert out.out == ""
    assert len(_records(w)) == 1

    # Table without key column
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", ws],
        repo_root=root, ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == ("factpull: notes has no key column, so its rows have no lasting name; "
                       "correct a table with a key column\n")
    assert out.out == ""
    assert len(_records(w)) == 1

    # --misread is not for --cell
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", ws],
        repo_root=root, ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == USAGE
    assert out.out == ""
    assert len(_records(w)) == 1

    # Missing fact
    rc = discrepancy_task.main(
        ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract", "--source", "a.eml",
         "--quote", "and 1,500 for phase two", "--note", "missed", "--workspace", ws],
        repo_root=root, ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert asked == []
    recs = _records(w)
    assert len(recs) == 2
    rec = recs[-1]
    mtarget = {"kind": "missing", "source_id": "a.eml", "message_id": None, "quote": "and 1,500 for phase two",
               "entity_type": "contract", "entity_name": "Alder", "attribute": "phase_two_value"}
    assert rec["verb"] == "missing"
    assert rec["value"] == "1500"
    assert rec["target"] == mtarget
    mid = rec["correction_id"]
    assert mid == _correction_id(mtarget, "missing", "1500", actor)
    assert out.out == ('Recorded missing ' + mid + ': a.eml "and 1,500 for phase two" now reads 1500. '
                       'The next build applies it.\n')

    # Withdraw unknown id
    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", ws],
        repo_root=root, ask=ask,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no correction nope in force\n"
    assert out.out == ""
    assert len(_records(w)) == 2