# hotdocs-criterion: sha256:a7fc317ef7279a12d97bd9c646fd242642673adf736709a7163e0f008b349557
import getpass
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-27T00:00:00Z"

USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)

ALDER_KEY = "attribute|contract|alder|value"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull").mkdir()
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    con.execute(
        "CREATE TABLE extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
        "pass_no INTEGER, started_at TIMESTAMPTZ)"
    )
    runs = [
        ("ra", "a.eml", "ha", 1, "2026-12-20 09:00:00+00"),
        ("rb0", "b.eml", "hb0", 1, "2026-12-19 10:00:00+00"),
        ("rb", "b.eml", "hb", 1, "2026-12-20 10:00:00+00"),
    ]
    for r in runs:
        con.execute("INSERT INTO extraction_run VALUES (?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))", list(r))
    con.execute(
        "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
    )
    observations = [
        ("oa", "ra", ALDER_KEY, "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
         "Alder is 1,000.", "c1"),
        ("ob", "rb", ALDER_KEY, "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
         "The Alder contract is 10,000.", "c1"),
        ("ob0", "rb0", ALDER_KEY, "b.eml", "m2", "attribute", "contract", "Alder", "value", "9000",
         "old", "c1"),
        ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None,
         "Alder", "c5"),
        ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract", "Brook",
         "value", "7", "Brook is 7.", "c6"),
        ("oz", "rb", ALDER_KEY, "b.eml", "m9", "attribute", "contract", "Alder", "value", "5",
         "5 it is.", "c1"),
    ]
    for o in observations:
        con.execute("INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(o))
    con.execute(
        "CREATE TABLE message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
    )
    con.execute("INSERT INTO message VALUES ('m1', 'a.eml', 'ann', '2026-01-05')")
    con.execute("INSERT INTO message VALUES ('m2', 'b.eml', 'bo', '2026-01-07')")
    con.close()
    return str(w)


def ledger_dir(w):
    return os.path.join(w, ".factpull", "ledger")


def snapshot(w):
    d = ledger_dir(w)
    out = {}
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    out[name] = f.read()
    return out


def correction_records(w):
    p = os.path.join(ledger_dir(w), "corrections.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def test_ambiguous_name_lists_current_attribute_statements(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w], now=NOW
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


@pytest.mark.parametrize("argv", USAGE_CASES)
def test_bad_combinations_print_usage(tmp_path, capsys, argv):
    w = build_workspace(tmp_path)
    before = snapshot(w)
    rc = discrepancy_task.main(argv + ["--note", "x", "--workspace", w], now=NOW)
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == USAGE
    assert captured.out == ""
    assert snapshot(w) == before


def test_missing_note_prints_usage(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = snapshot(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w], now=NOW)
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err == USAGE
    assert captured.out == ""
    assert snapshot(w) == before


def test_every_statement_already_says_value(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w], now=NOW
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert snapshot(w) == before


def test_unknown_observation_id(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w], now=NOW
    )
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: no observation nope\n"
    assert snapshot(w) == before


def test_default_actor():
    try:
        expected = "person:" + getpass.getuser()
    except Exception:
        expected = "person:unknown"
    assert discrepancy_task.default_actor() == expected


def test_other_persons_correction_is_not_replaced(tmp_path, capsys):
    w = build_workspace(tmp_path)
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1200", "--source-wrong", "--actor", "person:liam", "--note", "n",
         "--workspace", w],
        now="2026-12-26T00:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0
    first = correction_records(w)
    assert len(first) == 1
    assert first[0]["actor"] == "person:liam"
    assert first[0]["action"] == "corrected"

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y",
         "--workspace", w],
        now=NOW,
    )
    capsys.readouterr()
    assert rc == 0
    records = correction_records(w)
    new = records[len(first):]
    assert len(new) == 1
    assert new[0]["action"] == "corrected"
    assert new[0]["actor"] == "person:mia"
    assert not any(r["action"] == "withdrawn" for r in records)


def test_verb_from_flag_does_not_ask(tmp_path, capsys):
    w = build_workspace(tmp_path)
    discrepancy_task.main(
        ["correct", "--id", "ob", "1200", "--source-wrong", "--actor", "person:liam", "--note", "n",
         "--workspace", w],
        now="2026-12-26T00:00:00Z",
    )
    capsys.readouterr()
    before = correction_records(w)
    calls = []

    def ask(q):
        calls.append(q)
        return "9"

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w],
        now=NOW,
        ask=ask,
    )
    capsys.readouterr()
    assert calls == []
    assert rc == 0
    records = correction_records(w)
    corrected = [r for r in records[len(before):] if r["action"] == "corrected"]
    assert len(corrected) == 1
    assert corrected[0]["verb"] == "source_wrong"