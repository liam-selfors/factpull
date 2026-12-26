# hotdocs-criterion: sha256:25f4d3137a133f63500b0e2bde0de1f46a30dc69c3daefad4b885580b778e869
import getpass
import hashlib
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

ALDER_KEY = "attribute|contract|alder|value"


def _build_workspace(root):
    w = os.path.join(str(root), "w")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    db = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db)
    con.execute(
        "CREATE TABLE extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no INTEGER, "
        "started_at TIMESTAMPTZ)"
    )
    con.execute(
        "INSERT INTO extraction_run VALUES "
        "('ra', 'a.eml', 1, TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
        "('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
        "('rb0', 'b.eml', 1, TIMESTAMPTZ '2026-12-19 10:00:00+00')"
    )
    con.execute(
        "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, "
        "entity_name VARCHAR, attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR, "
        "location VARCHAR, confidence DOUBLE)"
    )
    rows = [
        ("oa", "ra", ALDER_KEY, "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
         "Alder is 1,000.", "c1"),
        ("ob", "rb", ALDER_KEY, "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
         "The Alder contract is 10,000.", "c1"),
        ("ob0", "rb0", ALDER_KEY, "b.eml", "m2", "attribute", "contract", "Alder", "value", "9000",
         "old", "c1"),
        ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None,
         None, "Alder", "c5"),
        ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract",
         "Brook", "value", "7", "Brook is 7.", "c6"),
        ("oz", "rb", ALDER_KEY, "b.eml", "m9", "attribute", "contract", "Alder", "value", "5",
         "5 it is.", "c1"),
    ]
    for r in rows:
        con.execute(
            "INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1.0)",
            list(r),
        )
    con.execute(
        "CREATE TABLE message (message_id VARCHAR, source_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
    )
    con.execute(
        "INSERT INTO message VALUES ('m1', 'a.eml', 'ann', '2026-01-05'), "
        "('m2', 'b.eml', 'bo', '2026-01-07')"
    )
    con.execute(
        "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
        "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
        "support INTEGER, runs INTEGER)"
    )
    con.execute(
        "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
        "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
        "opened_at TIMESTAMPTZ, support INTEGER, runs INTEGER)"
    )
    con.execute(
        "CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
    )
    con.close()
    return w


def _corrections_path(w):
    return os.path.join(w, ".factpull", "ledger", "corrections.jsonl")


def _snapshot(w):
    p = _corrections_path(w)
    if not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        return f.read()


def _records(w):
    p = _corrections_path(w)
    if not os.path.exists(p):
        return []
    out = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


@pytest.fixture
def w(tmp_path, monkeypatch):
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    return _build_workspace(tmp_path)


def test_several_statements_listed(w, capsys):
    before = _snapshot(w)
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
    assert _snapshot(w) == before


BAD_ARGS = [
    ["correct", "--id", "ob", "--source-wrong"],
    ["correct", "--id", "ob", "5", "--not-a-fact"],
    ["correct", "--id", "ob", "5", "6", "--source-wrong"],
    ["correct", "Alder"],
    ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml"],
    ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml",
     "--quote", "q", "--misread"],
    ["correct", "--id", "ob", "5", "--source-wrong", "--misread"],
    ["correct", "--id", "ob", "--cell", "t", "k", "c", "5", "--source-wrong"],
]


@pytest.mark.parametrize("args", BAD_ARGS)
def test_bad_combinations_print_usage(w, capsys, args):
    before = _snapshot(w)
    rc = discrepancy_task.main(args + ["--note", "x", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert cap.out == ""
    assert _snapshot(w) == before


def test_missing_note_prints_usage(w, capsys):
    before = _snapshot(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert cap.out == ""
    assert _snapshot(w) == before


def test_every_statement_already_says_value(w, capsys):
    before = _snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w]
    )
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert _snapshot(w) == before


def test_unknown_observation_id(w, capsys):
    before = _snapshot(w)
    rc = discrepancy_task.main(
        ["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w]
    )
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == "factpull: no observation nope\n"
    assert _snapshot(w) == before


def test_default_actor():
    try:
        expected = "person:" + getpass.getuser()
    except Exception:
        expected = "person:unknown"
    assert discrepancy_task.default_actor() == expected


def _correction_id(target, verb, value, actor):
    payload = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True,
                                         ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _write_liam_correction(w):
    target = {
        "kind": "statement",
        "source_id": "b.eml",
        "claim_id": "c1",
        "message_id": "m2",
        "stated_value": "10,000",
        "quote": "The Alder contract is 10,000.",
    }
    record = {
        "correction_id": _correction_id(target, "source_wrong", "1200", "person:liam"),
        "at": "2026-12-21T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "x",
        "verb": "source_wrong",
        "target": target,
        "value": "1200",
    }
    p = _corrections_path(w)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def test_other_person_does_not_replace_and_verb_flag_skips_ask(w, capsys):
    _write_liam_correction(w)
    n0 = len(_records(w))

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y",
         "--workspace", w]
    )
    capsys.readouterr()
    assert rc == 0
    new = _records(w)[n0:]
    assert len(new) == 1
    assert new[0]["action"] == "corrected"
    assert new[0]["actor"] == "person:mia"
    assert not any(r["action"] == "withdrawn" for r in new)

    n1 = len(_records(w))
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
    new = _records(w)[n1:]
    corrected = [r for r in new if r["action"] == "corrected"]
    assert len(corrected) == 1
    assert corrected[0]["verb"] == "source_wrong"