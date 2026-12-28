# hotdocs-criterion: sha256:d1c90856f8588e3a74d5ce074443acc6bb436f6e50e5f0cae9b6e72a90aa4b78
import json
import os

import pytest

import discrepancy_task

duckdb = pytest.importorskip("duckdb")

NOW = "2026-01-10T00:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_workspace(path, with_conversation=True):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write("")
    os.makedirs(os.path.join(path, ".factpull", "ledger"), exist_ok=True)
    db = os.path.join(path, "factpull.duckdb")
    con = duckdb.connect(db)
    try:
        con.execute("CREATE TABLE contracts (contract_id VARCHAR, entity_name VARCHAR, value BIGINT)")
        con.execute("INSERT INTO contracts VALUES ('ALD-1', 'Alder', 1500)")
        con.execute("CREATE TABLE notes (note_id VARCHAR, text VARCHAR)")
        con.execute("INSERT INTO notes VALUES ('N-1', 'hello')")
        con.execute(
            "CREATE TABLE factpull_provenance (entity VARCHAR, entity_key VARCHAR, field VARCHAR, "
            "source_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "INSERT INTO factpull_provenance VALUES "
            "('contracts', 'ALD-1', 'value', 'forecast.xlsx', 'row 1, column value', '1500', 1.0), "
            "('notes', 'N-1', 'text', 'notes.csv', 'row 1, column text', 'hello', 1.0)"
        )
        con.execute(
            "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "started_at TIMESTAMP, content_hash VARCHAR)"
        )
        if with_conversation:
            con.execute("CREATE TABLE conversation (conversation_id VARCHAR, source_id VARCHAR)")
            con.execute("INSERT INTO conversation VALUES ('c1', 'a.eml')")
        con.execute(
            "CREATE TABLE message (message_id VARCHAR, conversation_id VARCHAR, sender VARCHAR, "
            "sent_at VARCHAR, text VARCHAR)"
        )
        con.execute(
            "INSERT INTO message VALUES "
            "('m1', 'c1', 'ann', '2026-01-05', 'Alder costs 1,000 and 1,500 for phase two.'), "
            "('m2', 'c1', 'bo', '2026-01-07', 'Thanks.')"
        )
    finally:
        con.close()
    return path


def snapshot(ledger_dir):
    out = {}
    for root, _dirs, files in os.walk(ledger_dir):
        for name in files:
            p = os.path.join(root, name)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, ledger_dir)] = fh.read()
    return out


def read_corrections(ledger_dir):
    p = os.path.join(ledger_dir, "corrections.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def base_args(w):
    return ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--note", "x", "--workspace", w]


def test_ac_dtask_018_missing_checks_source_message_and_quote(tmp_path, capsys):
    repo_root = str(tmp_path / "repo_root")
    os.makedirs(repo_root)
    w = make_workspace(str(tmp_path / "w"))
    ledger_dir = os.path.join(w, ".factpull", "ledger")
    A = base_args(w)

    def run(extra):
        capsys.readouterr()
        rc = discrepancy_task.main(A + extra, repo_root=repo_root, now=NOW)
        out, err = capsys.readouterr()
        return rc, out, err

    failures = [
        (["--source", "forecast.xlsx", "--quote", "1500"],
         "factpull: forecast.xlsx is a table; correct a cell of it with factpull correct "
         "--cell TABLE KEY COLUMN VALUE\n"),
        (["--source", "b.eml", "--quote", "1500"],
         "factpull: b.eml is not a source of the last build; --missing takes mail, chat, a "
         "transcript or a document\n"),
        (["--source", "a.eml", "--message", "m9", "--quote", "1,500"],
         "factpull: no message m9 in a.eml\n"),
        (["--source", "a.eml", "--message", "m2", "--quote", "1,500 for phase two"],
         'factpull: a.eml doesn\'t contain "1,500 for phase two"; quote its own words\n'),
    ]
    for extra, expected in failures:
        before = snapshot(ledger_dir)
        rc, _out, err = run(extra)
        assert rc == 1, (extra, err)
        assert err == expected
        assert snapshot(ledger_dir) == before, extra

    # Success without --message.
    before_records = read_corrections(ledger_dir)
    rc, _out, err = run(["--source", "a.eml", "--quote", "1,500 for PHASE  two"])
    assert rc == 0, err
    records = read_corrections(ledger_dir)
    new = records[len(before_records):]
    matching = [r for r in new
                if r.get("action") == "corrected"
                and field(r["target"], "quote") == "1,500 for PHASE  two"]
    assert len(matching) == 1, new
    rec = matching[0]
    assert rec["verb"] == "missing"
    assert field(rec["target"], "kind") == "missing"
    assert field(rec["target"], "source_id") == "a.eml"
    assert field(rec["target"], "message_id") is None

    # Success with --message m1 and a line break in the quote.
    before_records = read_corrections(ledger_dir)
    rc, _out, err = run(["--source", "a.eml", "--message", "m1", "--quote", "and 1,500 for phase\ntwo"])
    assert rc == 0, err
    records = read_corrections(ledger_dir)
    new = records[len(before_records):]
    matching = [r for r in new
                if r.get("action") == "corrected"
                and field(r["target"], "quote") == "and 1,500 for phase\ntwo"]
    assert len(matching) == 1, new
    rec = matching[0]
    assert rec["verb"] == "missing"
    assert field(rec["target"], "message_id") == "m1"


def test_ac_dtask_018_no_conversation_table(tmp_path, capsys):
    repo_root = str(tmp_path / "repo_root")
    os.makedirs(repo_root)
    w2 = make_workspace(str(tmp_path / "w2"), with_conversation=False)
    ledger_dir = os.path.join(w2, ".factpull", "ledger")
    before = snapshot(ledger_dir)
    capsys.readouterr()
    rc = discrepancy_task.main(base_args(w2) + ["--source", "a.eml", "--quote", "1500"],
                               repo_root=repo_root, now=NOW)
    _out, err = capsys.readouterr()
    assert rc == 1
    assert err == ("factpull: a.eml is not a source of the last build; --missing takes mail, chat, a "
                   "transcript or a document\n")
    assert snapshot(ledger_dir) == before