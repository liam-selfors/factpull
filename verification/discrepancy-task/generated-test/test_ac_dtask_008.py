# hotdocs-criterion: sha256:c050a6610345d3e14bd846701cb4a7c451e4e4b8f745e1a6219caeb385414a1f
import getpass
import json
import os
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
    "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | "
    "factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE | "
    "factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
    "[--message ID] --note NOTE | "
    "factpull correct --withdraw CORRECTION_ID --note NOTE\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, started_at TIMESTAMPTZ)"
        )
        for row in [
            ("ra", "a.eml", 1, "2026-12-20 10:00:00+00"),
            ("rb", "b.eml", 1, "2026-12-20 10:00:00+00"),
            ("rb0", "b.eml", 1, "2026-12-19 10:00:00+00"),
        ]:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "quote VARCHAR, claim_id VARCHAR)"
        )
        for row in [
            ("oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute",
             "contract", "Alder", "value", "1000", "Alder is 1,000.", "c0"),
            ("ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute",
             "contract", "Alder", "value", "10,000", "The Alder contract is 10,000.", "c1"),
            ("ob0", "rb0", "attribute|contract|alder|value", "b.eml", "m2", "attribute",
             "contract", "Alder", "value", "9000", "old", "c1"),
            ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract",
             "Alder", None, None, "Alder", "c5"),
            ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute",
             "contract", "Brook", "value", "7", "Brook is 7.", "c6"),
            ("oz", "rb", "attribute|contract|alder|value", "b.eml", "m9", "attribute",
             "contract", "Alder", "value", "5", "5 it is.", "c1"),
        ]:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
        )
        for row in [("m1", "ann", "2026-01-05"), ("m2", "bo", "2026-01-07")]:
            con.execute("INSERT INTO main.message VALUES (?, ?, ?)", list(row))
    finally:
        con.close()
    return str(w)


def ledger_dir(w):
    return Path(w) / ".factpull" / "ledger"


def snapshot(w):
    d = ledger_dir(w)
    result = {}
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if p.is_file():
                result[p.name] = p.read_bytes()
    return result


def corrections(w):
    p = ledger_dir(w) / "corrections.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def test_several_statements_are_listed(workspace, capsys):
    w = workspace
    before = snapshot(w)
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
    assert snapshot(w) == before
    assert corrections(w) == []


@pytest.mark.parametrize(
    "args",
    [
        ["correct", "--id", "ob", "--source-wrong"],
        ["correct", "--id", "ob", "5", "--not-a-fact"],
        ["correct", "--id", "ob", "5", "6", "--source-wrong"],
        ["correct", "Alder"],
        ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml"],
        ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml",
         "--quote", "q", "--misread"],
        ["correct", "--id", "ob", "5", "--source-wrong", "--misread"],
        ["correct", "--id", "ob", "--cell", "t", "k", "c", "5", "--source-wrong"],
    ],
)
def test_bad_combinations_give_usage(workspace, capsys, args):
    w = workspace
    before = snapshot(w)
    rc = discrepancy_task.main(args + ["--note", "x", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == USAGE
    assert captured.out == ""
    assert snapshot(w) == before
    assert corrections(w) == []


def test_missing_note_gives_usage(workspace, capsys):
    w = workspace
    before = snapshot(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == USAGE
    assert captured.out == ""
    assert snapshot(w) == before
    assert corrections(w) == []


def test_every_statement_already_says_value(workspace, capsys):
    w = workspace
    before = snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert snapshot(w) == before
    assert corrections(w) == []


def test_unknown_observation_id(workspace, capsys):
    w = workspace
    before = snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: no observation nope\n"
    assert snapshot(w) == before
    assert corrections(w) == []


def test_default_actor():
    assert discrepancy_task.default_actor() == "person:" + getpass.getuser()


def test_other_actor_does_not_withdraw_and_verb_flag_skips_ask(workspace, capsys):
    w = workspace
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "12000", "--source-wrong", "--actor", "person:liam",
         "--note", "n", "--workspace", w],
        now="2026-12-26T10:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0
    first = corrections(w)
    assert len(first) >= 1

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia",
         "--note", "y", "--workspace", w]
    )
    capsys.readouterr()
    assert rc == 0
    second = corrections(w)
    assert second[: len(first)] == first
    added = second[len(first):]
    assert len(added) == 1
    assert added[0]["action"] == "corrected"
    assert added[0]["actor"] == "person:mia"
    assert not any(r["action"] == "withdrawn" for r in added)

    calls = []

    def ask(q):
        calls.append(q)
        return "9"

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w],
        ask=ask,
    )
    capsys.readouterr()
    assert calls == []
    assert rc == 0
    third = corrections(w)
    assert len(third) >= len(second)
    last = third[-1]
    assert last["verb"] == "source_wrong"