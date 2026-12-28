# hotdocs-criterion: sha256:dad3924e0ddcff1f68a6223627e1b811f2b6599b5439cd3e76d4cae71705584c
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-28T00:00:00Z"

CELL = (
    "factpull: a table cell is corrected as wrong in the source: "
    "factpull correct --cell TABLE KEY COLUMN VALUE --note NOTE\n"
)

CORRECT_USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
    "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] "
    "| factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE "
    "| factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
    "[--message ID] --note NOTE "
    "| factpull correct --withdraw CORRECTION_ID --note NOTE\n"
)

RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)

M = [
    "correct", "--missing", "Alder", "x", "1", "--type", "contract",
    "--source", "a.eml", "--note", "n",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute("CREATE TABLE main.contracts (contract_id VARCHAR, value VARCHAR)")
        con.execute("INSERT INTO main.contracts VALUES ('ALD-1', '12000')")
        con.execute(
            "CREATE TABLE main.factpull_provenance (entity VARCHAR, entity_key VARCHAR, "
            "field VARCHAR, source_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "INSERT INTO main.factpull_provenance VALUES "
            "('contracts', 'ALD-1', 'value', 'c.csv', 'row 2, column value', '12000', 1.0)"
        )
        con.execute("CREATE TABLE main.conversation (conversation_id VARCHAR, source_id VARCHAR)")
        con.execute("INSERT INTO main.conversation VALUES ('c1', 'a.eml')")
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, "
            "sender VARCHAR, sent_at VARCHAR, text VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.message VALUES (?, ?, ?, ?, ?)",
            ["m1", "c1", "ann", "2026-01-05", "-- and then --see the invoice: -500 for Alder"],
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, started_at TIMESTAMP, content_hash VARCHAR)"
        )
    finally:
        con.close()
    return str(w)


def _records(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def _corrections(w):
    return _records(os.path.join(w, ".factpull", "ledger", "corrections.jsonl"))


def _audit(w):
    return _records(os.path.join(w, ".factpull", "ledger", "audit.jsonl"))


def _assert_ledger_clean(w):
    assert _corrections(w) == []
    assert _audit(w) == []


def _call(capsys, argv):
    capsys.readouterr()
    code = discrepancy_task.main(argv, now=NOW)
    out, err = capsys.readouterr()
    return code, out, err


@pytest.mark.parametrize("verb", ["--not-a-fact", "--misread"])
def test_cell_with_other_verb_prints_cell_line(workspace, capsys, verb):
    w = workspace
    argv = ["correct", "--cell", "contracts", "ALD-1", "value", verb, "--note", "x", "--workspace", w]
    code, out, err = _call(capsys, argv)
    assert code == 3
    assert err == CELL
    _assert_ledger_clean(w)


@pytest.mark.parametrize(
    "args",
    [
        ["correct", "--cell", "contracts", "ALD-1", "value", "--not-a-fct", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "--source-wrong", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "5", "--note", "--source-wrong"],
        M + ["--quote", ""],
        M + ["--quote", "   "],
        M + ["--quote", "--see"],
    ],
)
def test_correct_usage_errors(workspace, capsys, args):
    w = workspace
    code, out, err = _call(capsys, args + ["--workspace", w])
    assert code == 3
    assert err == CORRECT_USAGE
    assert out == ""
    _assert_ledger_clean(w)


def test_resolve_option_not_taken_as_value(workspace, capsys):
    w = workspace
    code, out, err = _call(capsys, ["resolve", "d1", "--value", "--accept", "--workspace", w])
    assert code == 3
    assert err == RESOLVE_USAGE
    assert out == ""
    _assert_ledger_clean(w)


def test_all_refusals_leave_ledger_clean(workspace, capsys):
    w = workspace
    calls = [
        ["correct", "--cell", "contracts", "ALD-1", "value", "--not-a-fact", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "--misread", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "--not-a-fct", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "--source-wrong", "--note", "x"],
        ["correct", "--cell", "contracts", "ALD-1", "value", "5", "--note", "--source-wrong"],
        M + ["--quote", ""],
        M + ["--quote", "   "],
        M + ["--quote", "--see"],
        ["resolve", "d1", "--value", "--accept"],
    ]
    for args in calls:
        code, out, err = _call(capsys, args + ["--workspace", w])
        assert code == 3
        _assert_ledger_clean(w)


@pytest.mark.parametrize("q", ["--see the invoice", "-- and then", "--"])
def test_missing_quote_that_looks_like_dashes_is_a_value(workspace, capsys, q):
    w = workspace
    code, out, err = _call(capsys, M + ["--quote", q, "--workspace", w])
    assert code == 0, err
    records = _corrections(w)
    assert len(records) == 1
    rec = records[-1]
    assert rec["action"] == "corrected"
    assert rec["verb"] == "missing"
    target = rec["target"]
    assert target["kind"] == "missing"
    assert target["quote"] == q
    assert target["source_id"] == "a.eml"


def test_missing_quotes_in_sequence(workspace, capsys):
    w = workspace
    for i, q in enumerate(["--see the invoice", "-- and then", "--"], start=1):
        code, out, err = _call(capsys, M + ["--quote", q, "--workspace", w])
        assert code == 0, err
        records = _corrections(w)
        corrected = [r for r in records if r["action"] == "corrected"]
        assert len(corrected) == i
        assert corrected[-1]["target"]["kind"] == "missing"
        assert corrected[-1]["target"]["quote"] == q


def test_cell_negative_value_is_a_value(workspace, capsys):
    w = workspace
    argv = ["correct", "--cell", "contracts", "ALD-1", "value", "-500", "--note", "x", "--workspace", w]
    code, out, err = _call(capsys, argv)
    assert code == 0, err
    records = _corrections(w)
    assert len(records) == 1
    rec = records[0]
    assert rec["action"] == "corrected"
    assert rec["value"] == "-500"
    assert rec["verb"] == "source_wrong"
    assert rec["target"]["kind"] == "cell"
    assert rec["target"]["table"] == "contracts"
    assert rec["target"]["row_key"] == "ALD-1"
    assert rec["target"]["column"] == "value"