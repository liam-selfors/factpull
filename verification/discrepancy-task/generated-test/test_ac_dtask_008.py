# hotdocs-criterion: sha256:4e786208937a464bd579cb0a5f72d6010731b94b55b5a501150b283cfe04b34f
import getpass
import json
import os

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

NOW = "2026-12-27T12:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / "sources").mkdir()
    (w / "sources" / "a.eml").write_text("Alder is 1,000.\n", encoding="utf-8")
    (w / "sources" / "b.eml").write_text("The Alder contract is 10,000.\n", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db = str(w / "factpull.duckdb")
    con = duckdb.connect(db)
    con.execute(
        "CREATE TABLE extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no INTEGER, "
        "started_at TIMESTAMPTZ)"
    )
    runs = [
        ("ra", "a.eml", 1, "2026-12-20 10:00:00+00"),
        ("rb0", "b.eml", 1, "2026-12-19 10:00:00+00"),
        ("rb", "b.eml", 1, "2026-12-20 11:00:00+00"),
    ]
    for r in runs:
        con.execute("INSERT INTO extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))", list(r))
    con.execute(
        "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
    )
    ck = "attribute|contract|alder|value"
    obs = [
        ("oa", "ra", ck, "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
         "Alder is 1,000.", "c1"),
        ("ob", "rb", ck, "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
         "The Alder contract is 10,000.", "c1"),
        ("ob0", "rb0", ck, "b.eml", "m2", "attribute", "contract", "Alder", "value", "9000",
         "old", "c1"),
        ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None,
         "Alder", "c5"),
        ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract", "Brook",
         "value", "7", "Brook is 7.", "c6"),
        ("oz", "rb", ck, "b.eml", "m9", "attribute", "contract", "Alder", "value", "5", "5 it is.", "c1"),
    ]
    for o in obs:
        con.execute("INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(o))
    con.execute(
        "CREATE TABLE message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
    )
    con.execute("INSERT INTO message VALUES ('m1', 'a.eml', 'ann', '2026-01-05')")
    con.execute("INSERT INTO message VALUES ('m2', 'b.eml', 'bo', '2026-01-07')")
    con.execute(
        "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, support INTEGER, runs INTEGER)"
    )
    con.execute(
        "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
        "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
        "opened_at TIMESTAMPTZ)"
    )
    con.execute("CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)")
    con.close()
    return str(w)


def ledger_snapshot(w):
    d = os.path.join(w, ".factpull", "ledger")
    out = {}
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    out[name] = f.read()
    return out


def corrections(w):
    p = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def test_ambiguous_name_lists_statements(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = ledger_snapshot(w)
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
    assert ledger_snapshot(w) == before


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
def test_usage_errors(tmp_path, capsys, args):
    w = build_workspace(tmp_path)
    before = ledger_snapshot(w)
    rc = discrepancy_task.main(args + ["--note", "x", "--workspace", w], now=NOW)
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert cap.out == ""
    assert ledger_snapshot(w) == before


def test_missing_note_is_usage(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = ledger_snapshot(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w], now=NOW)
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert cap.out == ""
    assert ledger_snapshot(w) == before


def test_every_statement_already_says(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = ledger_snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w], now=NOW
    )
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert ledger_snapshot(w) == before


def test_no_observation(tmp_path, capsys):
    w = build_workspace(tmp_path)
    before = ledger_snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w], now=NOW
    )
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == "factpull: no observation nope\n"
    assert ledger_snapshot(w) == before


def test_default_actor():
    try:
        expected = "person:" + getpass.getuser()
    except Exception:
        expected = "person:unknown"
    assert discrepancy_task.default_actor() == expected


def test_other_actor_does_not_replace_and_flag_skips_ask(tmp_path, capsys):
    w = build_workspace(tmp_path)
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "12000", "--source-wrong", "--actor", "person:liam", "--note", "n",
         "--workspace", w],
        now="2026-12-27T10:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0
    before = corrections(w)
    assert len(before) == 1
    assert before[0]["actor"] == "person:liam"

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y",
         "--workspace", w],
        now="2026-12-27T11:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0
    after = corrections(w)
    new = after[len(before):]
    assert after[: len(before)] == before
    assert len(new) == 1
    assert new[0]["action"] == "corrected"
    assert new[0]["actor"] == "person:mia"
    assert not any(r["action"] == "withdrawn" for r in new)

    calls = []

    def ask(q):
        calls.append(q)
        return "9"

    count = len(after)
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w],
        now="2026-12-27T12:00:00Z",
        ask=ask,
    )
    capsys.readouterr()
    assert rc == 0
    assert calls == []
    final = corrections(w)
    assert len(final) > count
    last = final[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "source_wrong"
    assert last["value"] == "1500"
    assert last["actor"] == discrepancy_task.default_actor()