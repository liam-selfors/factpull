# hotdocs-criterion: sha256:5d74bbacb377114cb6f372cd911249966fa2029961ac12ace4b221710eb39d65
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-01-10T00:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_workspace(root, with_conversation=True):
    root = str(root)
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    os.makedirs(os.path.join(root, ".factpull", "ledger"), exist_ok=True)
    db_path = os.path.join(root, "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE contracts (contract_id VARCHAR, phase_two_value VARCHAR)")
        con.execute("INSERT INTO contracts VALUES ('ALD-1', '10000')")
        con.execute("CREATE TABLE notes (note_id VARCHAR, text VARCHAR)")
        con.execute("INSERT INTO notes VALUES ('N1', 'Alder signed')")
        con.execute(
            "CREATE TABLE factpull_provenance (entity VARCHAR, entity_key VARCHAR, field VARCHAR, "
            "source_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "INSERT INTO factpull_provenance VALUES "
            "('contracts', 'ALD-1', 'phase_two_value', 'forecast.xlsx', 'row 1, column phase_two_value', '10000', 1.0), "
            "('notes', 'N1', 'text', 'notes.csv', 'row 1, column text', 'Alder signed', 1.0)"
        )
        con.execute(
            "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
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
    return root


def base_args(w):
    return ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract",
            "--note", "x", "--workspace", w]


def ledger_snapshot(w):
    ledger = os.path.join(w, ".factpull", "ledger")
    snap = {}
    if not os.path.isdir(ledger):
        return snap
    for dirpath, _dirs, files in os.walk(ledger):
        for name in files:
            p = os.path.join(dirpath, name)
            with open(p, "rb") as f:
                snap[os.path.relpath(p, ledger)] = f.read()
    return snap


def correction_records(w):
    path = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def ask_never(question):
    raise AssertionError("ask must not be called for --missing")


def run(capsys, argv):
    capsys.readouterr()
    code = discrepancy_task.main(argv, now=NOW, ask=ask_never)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


TABLE_ERR = ("factpull: forecast.xlsx is a table; correct a cell of it with factpull correct "
             "--cell TABLE KEY COLUMN VALUE\n")
NOT_SOURCE_B = ("factpull: b.eml is not a source of the last build; --missing takes mail, chat, a "
                "transcript or a document\n")
NOT_SOURCE_A = ("factpull: a.eml is not a source of the last build; --missing takes mail, chat, a "
                "transcript or a document\n")


@pytest.mark.parametrize(
    "extra, expected_err",
    [
        (["--source", "forecast.xlsx", "--quote", "1500"], TABLE_ERR),
        (["--source", "b.eml", "--quote", "1500"], NOT_SOURCE_B),
        (["--source", "a.eml", "--message", "m9", "--quote", "1,500"],
         "factpull: no message m9 in a.eml\n"),
        (["--source", "a.eml", "--message", "m2", "--quote", "1,500 for phase two"],
         'factpull: a.eml doesn\'t contain "1,500 for phase two"; quote its own words\n'),
    ],
)
def test_missing_refusals_record_nothing(tmp_path, capsys, extra, expected_err):
    w = make_workspace(tmp_path / "w")
    before = ledger_snapshot(w)
    code, _out, err = run(capsys, base_args(w) + extra)
    assert code == 1
    assert err == expected_err
    assert ledger_snapshot(w) == before
    assert correction_records(w) == []


def test_missing_without_message_matches_any_message_casefolded(tmp_path, capsys):
    w = make_workspace(tmp_path / "w")
    code, _out, err = run(capsys, base_args(w) + ["--source", "a.eml", "--quote", "1,500 for PHASE  two"])
    assert code == 0, err
    records = [r for r in correction_records(w) if field(r, "action") == "corrected"]
    assert len(records) == 1
    rec = records[0]
    assert field(rec, "verb") == "missing"
    target = field(rec, "target")
    assert field(target, "kind") == "missing"
    assert field(target, "quote") == "1,500 for PHASE  two"
    assert field(target, "message_id") is None
    assert field(target, "source_id") == "a.eml"


def test_missing_with_message_and_newline_in_quote(tmp_path, capsys):
    w = make_workspace(tmp_path / "w")
    code, _out, err = run(
        capsys,
        base_args(w) + ["--source", "a.eml", "--message", "m1", "--quote", "and 1,500 for phase\ntwo"],
    )
    assert code == 0, err
    records = [r for r in correction_records(w) if field(r, "action") == "corrected"]
    assert len(records) == 1
    rec = records[0]
    assert field(rec, "verb") == "missing"
    target = field(rec, "target")
    assert field(target, "message_id") == "m1"


def test_no_conversation_table_means_not_a_source(tmp_path, capsys):
    w2 = make_workspace(tmp_path / "w2", with_conversation=False)
    before = ledger_snapshot(w2)
    code, _out, err = run(capsys, base_args(w2) + ["--source", "a.eml", "--quote", "1500"])
    assert code == 1
    assert err == NOT_SOURCE_A
    assert ledger_snapshot(w2) == before
    assert correction_records(w2) == []