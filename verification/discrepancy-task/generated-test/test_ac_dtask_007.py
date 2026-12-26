# hotdocs-criterion: sha256:a814ac4c7cbc308c078f27d4baec0002c1bbc5debb843ca70a8cf466ae48442c
import hashlib
import json
import os
from pathlib import Path

import duckdb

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


def tool_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def make_workspace(tmp_path):
    w = tmp_path / "ws"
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
            "('contracts', 'ALD-1', 'value', 'forecast.xlsx', 'row 2, column value of sheet Sheet1', '10000', 1.0), "
            "('notes', '1', 'text', 'notes.csv', 'line 2, column text', 'hi', 1.0)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, claim_id VARCHAR, claim_key VARCHAR, message_id VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, quote VARCHAR, "
            "location VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, started_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, "
            "sent_at TIMESTAMP, subject VARCHAR)"
        )
    finally:
        con.close()
    return w


def read_records(w):
    path = Path(w) / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def expected_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_ac_dtask_007(tmp_path, capsys):
    w = make_workspace(tmp_path)
    ws = str(w)
    root = tool_root()
    actor = discrepancy_task.default_actor()

    asked = []

    def ask(question):
        asked.append(question)
        return "2"

    # 1. cell correction
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", ws],
        repo_root=root,
        now="2026-12-26T10:00:00Z",
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert asked == []
    records = read_records(w)
    assert len(records) == 1
    rec = records[0]
    target = {
        "kind": "cell",
        "source_id": "forecast.xlsx",
        "table": "contracts",
        "row_key": "ALD-1",
        "column": "value",
        "stated_value": "10000",
    }
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == target
    assert rec["action"] == "corrected"
    assert rec["at"] == "2026-12-26T10:00:00Z"
    assert rec["note"] == "per invoice"
    assert rec["actor"] == actor
    cid = rec["correction_id"]
    assert cid == expected_id(target, "source_wrong", "1000", actor)
    assert out == (
        "Recorded source_wrong " + cid
        + ": contracts ALD-1 value (10000) now reads 1000. The next build applies it.\n"
    )

    # 2. cell not found
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", ws],
        repo_root=root,
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert out == ""
    assert len(read_records(w)) == 1

    # 3. table without key column
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", ws],
        repo_root=root,
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == (
        "factpull: notes has no key column, so its rows have no lasting name; correct a table with a key column\n"
    )
    assert out == ""
    assert len(read_records(w)) == 1

    # 4. --misread with --cell is a usage error
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", ws],
        repo_root=root,
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == USAGE
    assert out == ""
    assert len(read_records(w)) == 1
    assert asked == []

    # 5. missing fact
    rc = discrepancy_task.main(
        [
            "correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
            "--workspace", ws,
        ],
        repo_root=root,
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    records = read_records(w)
    assert len(records) == 2
    mrec = records[1]
    mtarget = {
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
    assert mrec["target"] == mtarget
    assert mrec["action"] == "corrected"
    mid = mrec["correction_id"]
    assert mid == expected_id(mtarget, "missing", "1500", mrec["actor"])
    assert out == (
        "Recorded missing " + mid
        + ': a.eml "and 1,500 for phase two" now reads 1500. The next build applies it.\n'
    )

    # 6. withdraw unknown
    rc = discrepancy_task.main(
        ["correct", "--withdraw", "nope", "--note", "x", "--workspace", ws],
        repo_root=root,
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no correction nope in force\n"
    assert out == ""
    assert len(read_records(w)) == 2
    assert asked == []