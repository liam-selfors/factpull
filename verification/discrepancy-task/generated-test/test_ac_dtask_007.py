# hotdocs-criterion: sha256:bf295f2a74b289ba6b970b1a27b3d8af2879222f813dee09f6c6296145b6bf0c
import json
import os

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workspace(w):
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    os.makedirs(os.path.join(w, ".factpull", "ledger"), exist_ok=True)
    db_path = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.contracts (contract_id VARCHAR, value VARCHAR)")
        con.execute("INSERT INTO main.contracts VALUES (?, ?)", ["ALD-1", "10000"])
        con.execute("CREATE TABLE main.notes (notes_key BIGINT, text VARCHAR)")
        con.execute("INSERT INTO main.notes VALUES (?, ?)", [1, "hi"])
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
        con.execute("INSERT INTO main.conversation VALUES (?, ?)", ["c1", "a.eml"])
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


def _records(w):
    path = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def test_ac_dtask_007(tmp_path, capsys):
    w = str(tmp_path / "ws")
    os.makedirs(w)
    _build_workspace(w)
    capsys.readouterr()

    asked = []

    def ask(question):
        asked.append(question)
        raise AssertionError("ask must not be called for --cell")

    # 1. A cell correction is recorded as source_wrong without asking.
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", w],
        now="2026-12-26T10:00:00Z",
        ask=ask,
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert asked == []
    recs = _records(w)
    cell_recs = [r for r in recs if r.get("verb") == "source_wrong" and r.get("action") == "corrected"]
    assert len(cell_recs) == 1, recs
    rec = cell_recs[0]
    assert field(rec, "verb") == "source_wrong"
    assert field(rec, "value") == "1000"
    assert field(rec, "target") == {
        "kind": "cell",
        "source_id": "forecast.xlsx",
        "table": "contracts",
        "row_key": "ALD-1",
        "column": "value",
        "stated_value": "10000",
    }
    cid = field(rec, "correction_id")
    assert out == (
        "Recorded source_wrong " + cid + ": contracts ALD-1 value (10000) now reads 1000. "
        "The next build applies it.\n"
    )
    count = len(_records(w))

    # 2. A cell not found.
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", w]
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no cell value in row ALD-9 of contracts\n"
    assert len(_records(w)) == count

    # 3. A table without a key column.
    rc = discrepancy_task.main(
        ["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", w]
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == (
        "factpull: notes has no key column, so its rows have no lasting name; "
        "correct a table with a key column\n"
    )
    assert len(_records(w)) == count

    # 4. --cell with --misread.
    rc = discrepancy_task.main(
        ["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", w]
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == (
        "factpull: a table cell is corrected as wrong in the source: factpull correct --cell "
        "TABLE KEY COLUMN VALUE --note NOTE\n"
    )
    assert len(_records(w)) == count

    # 5. A missing fact.
    rc = discrepancy_task.main(
        [
            "correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--source", "a.eml", "--quote", "and 1,500 for phase two", "--note", "missed",
            "--workspace", w,
        ]
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    missing = [r for r in _records(w) if r.get("verb") == "missing" and r.get("action") == "corrected"]
    assert len(missing) == 1
    mrec = missing[0]
    assert field(mrec, "value") == "1500"
    assert field(mrec, "target") == {
        "kind": "missing",
        "source_id": "a.eml",
        "message_id": None,
        "quote": "and 1,500 for phase two",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "phase_two_value",
    }
    mid = field(mrec, "correction_id")
    assert out == (
        "Recorded missing " + mid + ': a.eml "and 1,500 for phase two" now reads 1500. '
        "The next build applies it.\n"
    )
    count = len(_records(w))

    # 6. Withdrawing an unknown correction.
    rc = discrepancy_task.main(["correct", "--withdraw", "nope", "--note", "x", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no correction nope in force\n"
    assert len(_records(w)) == count