# hotdocs-criterion: sha256:badc3ab38a183a071658e9db45c54f453e8131402db9919944f1b1b095ff3d76
import getpass
import json
import os
from pathlib import Path

import pytest

import discrepancy_task

duckdb = pytest.importorskip("duckdb")

NOW = "2026-12-26T00:00:00Z"

USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _build_workspace(root):
    w = os.path.join(str(root), "ws")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    db = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db)
    con.execute(
        "CREATE TABLE extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no INTEGER, "
        "started_at TIMESTAMPTZ)"
    )
    runs = [
        ("ra", "a.eml", 1, "2026-12-20 10:00:00+00"),
        ("rb", "b.eml", 1, "2026-12-20 10:00:00+00"),
        ("rb0", "b.eml", 1, "2026-12-19 10:00:00+00"),
    ]
    for r in runs:
        con.execute("INSERT INTO extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))", list(r))
    con.execute(
        "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR, location VARCHAR, "
        "confidence DOUBLE)"
    )
    ak = "attribute|contract|alder|value"
    obs = [
        ("oa", "ra", ak, "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
         "Alder is 1,000.", "c1"),
        ("ob", "rb", ak, "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
         "The Alder contract is 10,000.", "c1"),
        ("ob0", "rb0", ak, "b.eml", "m2", "attribute", "contract", "Alder", "value", "9000", "old", "c1"),
        ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None,
         "Alder", "c5"),
        ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract", "Brook",
         "value", "7", "Brook is 7.", "c6"),
        ("oz", "rb", ak, "b.eml", "m9", "attribute", "contract", "Alder", "value", "5", "5 it is.", "c1"),
    ]
    for o in obs:
        con.execute(
            "INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1.0)", list(o)
        )
    con.execute("CREATE TABLE message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
    con.execute("INSERT INTO message VALUES ('m1', 'ann', '2026-01-05')")
    con.execute("INSERT INTO message VALUES ('m2', 'bo', '2026-01-07')")
    con.execute(
        "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, support INTEGER, runs INTEGER)"
    )
    con.execute(
        "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
        "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, opened_at TIMESTAMPTZ, "
        "entity_type VARCHAR, entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
        "current_value VARCHAR, support INTEGER, runs INTEGER)"
    )
    con.execute("CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)")
    con.execute(
        "CREATE TABLE factpull_provenance (entity VARCHAR, entity_key VARCHAR, field VARCHAR, "
        "source_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
    )
    con.close()
    return w


def _corr_path(w):
    return os.path.join(w, ".factpull", "ledger", "corrections.jsonl")


def _snapshot(w):
    p = _corr_path(w)
    if not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        return f.read()


def _records(w):
    p = _corr_path(w)
    if not os.path.exists(p):
        return []
    out = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def _main(argv, **kw):
    kw.setdefault("now", NOW)
    return discrepancy_task.main(argv, repo_root=_repo_root(), **kw)


@pytest.fixture
def w(tmp_path):
    return _build_workspace(tmp_path)


def test_several_statements_listed(w, capsys):
    before = _snapshot(w)
    rc = _main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w])
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        'ob  b.eml  bo  2026-01-07  "The Alder contract is 10,000."  = 10,000\n'
        'oz  b.eml  -  -  "5 it is."  = 5\n'
        'Name one: factpull correct --id oa ...\n'
    )
    assert _snapshot(w) == before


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
def test_bad_combinations_usage(w, capsys, args):
    before = _snapshot(w)
    rc = _main(args + ["--note", "x", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert cap.out == ""
    assert _snapshot(w) == before


def test_missing_note_usage(w, capsys):
    before = _snapshot(w)
    rc = _main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 3
    assert cap.err == USAGE
    assert _snapshot(w) == before


def test_every_statement_already_says(w, capsys):
    before = _snapshot(w)
    rc = _main(["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == 'factpull: every statement of value for "Brook" already says 7\n'
    assert _snapshot(w) == before


def test_no_observation(w, capsys):
    before = _snapshot(w)
    rc = _main(["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w])
    cap = capsys.readouterr()
    assert rc == 1
    assert cap.err == "factpull: no observation nope\n"
    assert _snapshot(w) == before


def test_default_actor():
    assert discrepancy_task.default_actor() == "person:" + getpass.getuser()


def _liam_corrects(w, capsys):
    rc = _main(["correct", "--id", "ob", "1200", "--source-wrong", "--actor", "person:liam",
                "--note", "n", "--workspace", w])
    capsys.readouterr()
    assert rc == 0
    assert len(_records(w)) == 1


def test_other_person_does_not_replace(w, capsys):
    _liam_corrects(w, capsys)
    n = len(_records(w))
    rc = _main(["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia",
                "--note", "y", "--workspace", w])
    capsys.readouterr()
    assert rc == 0
    new = _records(w)[n:]
    assert len(new) == 1
    assert new[0]["action"] == "corrected"
    assert new[0]["actor"] == "person:mia"
    assert not any(r["action"] == "withdrawn" for r in new)


def test_verb_flag_means_ask_not_called(w, capsys):
    _liam_corrects(w, capsys)
    n = len(_records(w))
    calls = []

    def ask(q):
        calls.append(q)
        return "9"

    rc = _main(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w],
               ask=ask)
    capsys.readouterr()
    assert calls == []
    assert rc == 0
    recs = _records(w)
    corrected = [r for r in recs[n:] if r["action"] == "corrected"]
    if corrected:
        assert corrected[-1]["verb"] == "source_wrong"
    else:
        assert recs[-1]["verb"] == "source_wrong"