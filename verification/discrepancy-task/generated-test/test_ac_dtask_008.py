# hotdocs-criterion: sha256:060e2818bfc311c1af94946b5ea810d4cdb479caf37c84a4fa9fcb80dbddee2d
import getpass
import json
import os

import duckdb
import pytest

import discrepancy_task


CORRECT_USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
    "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | "
    "factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE | "
    "factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
    "[--message ID] --note NOTE | factpull correct --withdraw CORRECTION_ID --note NOTE\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_db(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "started_at TIMESTAMPTZ)"
        )
        for run_id, source_id, pass_no, started_at in [
            ("ra", "a.eml", 1, "2026-12-20 10:00:00+00"),
            ("rb", "b.eml", 1, "2026-12-20 10:00:00+00"),
            ("rb0", "b.eml", 1, "2026-12-19 10:00:00+00"),
        ]:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                [run_id, source_id, pass_no, started_at],
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        rows = [
            ("oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute", "contract", "Alder",
             "value", "1000", "Alder is 1,000.", "c0"),
            ("ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder",
             "value", "10,000", "The Alder contract is 10,000.", "c1"),
            ("ob0", "rb0", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder",
             "value", "9000", "old", "c1"),
            ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None,
             "Alder", "c5"),
            ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract", "Brook",
             "value", "7", "Brook is 7.", "c6"),
            ("oz", "rb", "attribute|contract|alder|value", "b.eml", "m9", "attribute", "contract", "Alder",
             "value", "5", "5 it is.", "c1"),
        ]
        for row in rows:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(row)
            )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m1", "ann", "2026-01-05"])
        con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m2", "bo", "2026-01-07"])
    finally:
        con.close()


@pytest.fixture
def w(tmp_path):
    ws = tmp_path / "w"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    (ws / ".factpull" / "ledger").mkdir(parents=True)
    _build_db(str(ws / "factpull.duckdb"))
    assert not (ws / ".factpull" / "state.json").exists()
    return str(ws)


def _ledger_snapshot(w):
    ledger = os.path.join(w, ".factpull", "ledger")
    snap = {}
    for root, _dirs, files in os.walk(ledger):
        for name in files:
            p = os.path.join(root, name)
            with open(p, "rb") as fh:
                snap[os.path.relpath(p, ledger)] = fh.read()
    return snap


def _corrections(w):
    p = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.exists(p):
        return []
    out = []
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def test_several_statements_listed_in_table_order(w, capsys):
    before = _ledger_snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'ob  b.eml  bo  2026-01-07  "The Alder contract is 10,000."  = 10,000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )
    assert _ledger_snapshot(w) == before


USAGE_CASES = [
    ["correct", "--id", "ob", "--source-wrong"],
    ["correct", "--id", "ob", "5", "--not-a-fact"],
    ["correct", "--id", "ob", "5", "6", "--source-wrong"],
    ["correct", "Alder"],
    ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml"],
    ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml", "--quote", "q",
     "--misread"],
    ["correct", "--id", "ob", "5", "--source-wrong", "--misread"],
    ["correct", "--id", "ob", "--cell", "t", "k", "c", "5", "--source-wrong"],
]


@pytest.mark.parametrize("args", USAGE_CASES)
def test_bad_combinations_print_usage(w, capsys, args):
    before = _ledger_snapshot(w)
    rc = discrepancy_task.main(list(args) + ["--note", "x", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == CORRECT_USAGE
    assert captured.out == ""
    assert _ledger_snapshot(w) == before


def test_missing_note_prints_usage(w, capsys):
    before = _ledger_snapshot(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == CORRECT_USAGE
    assert captured.out == ""
    assert _ledger_snapshot(w) == before


def test_every_statement_already_says_value(w, capsys):
    before = _ledger_snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert _ledger_snapshot(w) == before


def test_unknown_observation_id(w, capsys):
    before = _ledger_snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: no observation nope\n"
    assert _ledger_snapshot(w) == before


def test_default_actor():
    assert discrepancy_task.default_actor() == "person:" + getpass.getuser()


def test_other_actor_correction_and_verb_flag_skips_ask(w, capsys):
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "12000", "--source-wrong", "--actor", "person:liam", "--note", "n",
         "--workspace", w],
        now="2026-12-26T10:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0

    before = _corrections(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y",
         "--workspace", w]
    )
    capsys.readouterr()
    assert rc == 0
    after = _corrections(w)
    assert after[: len(before)] == before
    new = after[len(before):]
    assert len(new) == 1
    assert new[0]["action"] == "corrected"
    assert new[0]["actor"] == "person:mia"
    assert not any(r.get("action") == "withdrawn" for r in after)

    calls = []

    def ask(question):
        calls.append(question)
        return "9"

    before = _corrections(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w],
        ask=ask,
    )
    capsys.readouterr()
    assert calls == []
    assert rc == 0
    after = _corrections(w)
    new = after[len(before):]
    corrected = [r for r in new if r.get("action") == "corrected"]
    assert len(corrected) == 1
    assert corrected[0]["verb"] == "source_wrong"
    assert corrected[0]["value"] == "1500"