# hotdocs-criterion: sha256:5c606ee4ea2ac03eb0c2348584c7d215a8f4a39ce8c2a40381f991529bccb681
import hashlib
import io
import json
import os
import sys

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read_records(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
    con.execute(
        "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, started_at TIMESTAMPTZ)"
    )
    con.execute(
        "INSERT INTO main.extraction_run VALUES "
        "('ra', 'a.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
        "('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00')"
    )
    con.execute(
        "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
    )
    con.execute(
        "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ["oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute", "contract", "Alder",
         "value", "1000", "Alder is 1,000.", "c0"],
    )
    con.execute(
        "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ["ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder",
         "value", "10,000", "The Alder contract is 10,000.", "c1"],
    )
    con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
    con.execute("INSERT INTO main.message VALUES ('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')")
    con.close()
    return str(w)


def test_ac_dtask_006_correct_statements(tmp_path, capsys, monkeypatch):
    w = make_workspace(tmp_path)
    corrections = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    actor = discrepancy_task.default_actor()
    target = {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "The Alder contract is 10,000.",
        "stated_value": "10,000",
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }
    capsys.readouterr()

    # First correction: oa already says 1000, so ob is the one target.
    argv1 = ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w]
    rc = discrepancy_task.main(list(argv1), now="2026-12-26T10:00:00Z")
    out = capsys.readouterr()
    assert rc == 0, out.err
    recs = read_records(corrections)
    assert len(recs) == 1
    r = recs[0]
    assert r["actor"] == actor
    assert r["verb"] == "source_wrong"
    assert r["value"] == "1000"
    assert r["action"] == "corrected"
    assert r["target"] == target
    id1 = r["correction_id"]
    assert id1 == correction_id(target, "source_wrong", "1000", actor)
    assert out.out == (
        "Recorded source_wrong " + id1 + ': b.eml "The Alder contract is 10,000." now reads 1000. '
        "The next build applies it.\n"
    )

    # Same call again: already recorded.
    discrepancy_task.main(list(argv1), now="2026-12-26T10:00:00Z")
    out = capsys.readouterr()
    assert out.out == "Already recorded: " + id1 + ".\n"
    assert len(read_records(corrections)) == 1

    # Ambiguous: both statements listed, nothing recorded.
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert len(read_records(corrections)) == 1
    lines = out.out.splitlines()
    oa_lines = [ln for ln in lines if ln.startswith("oa")]
    ob_lines = [ln for ln in lines if ln.startswith("ob")]
    assert len(oa_lines) == 1 and len(ob_lines) == 1, out.out
    for ln, src, sender, sent, quote in (
        (oa_lines[0], "a.eml", "ann", "2026-01-05", "Alder is 1,000."),
        (ob_lines[0], "b.eml", "bo", "2026-01-07", "The Alder contract is 10,000."),
    ):
        assert src in ln
        assert sender in ln
        assert sent in ln
        assert '"' + quote + '"' in ln
    assert lines.index(oa_lines[0]) < lines.index(ob_lines[0])
    assert "Name one: factpull correct --id oa ..." in out.out
    assert out.out.index("Name one:") > out.out.index(ob_lines[0])

    # Same actor, same statement, another value: withdraw then correct.
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    recs = read_records(corrections)
    assert len(recs) == 3
    assert recs[1]["action"] == "withdrawn"
    assert recs[1]["correction_id"] == id1
    assert recs[2]["action"] == "corrected"
    assert recs[2]["value"] == "1500"
    assert recs[2]["verb"] == "source_wrong"
    assert recs[2]["target"] == target
    id2 = recs[2]["correction_id"]
    assert id2 == correction_id(target, "source_wrong", "1500", actor)

    # Not found, with closest name.
    rc = discrepancy_task.main(
        ["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == 'factpull: no statement of value for "Aldr"; closest: Alder\n'
    assert len(read_records(corrections)) == 3

    # No verb: ask chooses 3 -> not_a_fact.
    asked = []

    def ask(q):
        asked.append(q)
        return "3"

    rc = discrepancy_task.main(["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=ask)
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert len(asked) == 1
    recs = read_records(corrections)
    last = recs[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "not_a_fact"
    assert last["value"] is None
    id3 = last["correction_id"]
    assert id3 == correction_id(target, "not_a_fact", None, actor)
    count_before = len(recs)

    # No verb, no way to ask.
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    rc = discrepancy_task.main(["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=None)
    out = capsys.readouterr()
    assert rc == 3
    assert out.err.startswith("factpull: say what is wrong: --source-wrong VALUE")
    assert len(read_records(corrections)) == count_before

    # Withdraw the not_a_fact correction.
    rc = discrepancy_task.main(["correct", "--withdraw", id3, "--note", "wrong one", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Withdrew " + id3 + ". The next build uses the statement as stated.\n"
    recs = read_records(corrections)
    assert len(recs) == count_before + 1
    assert recs[-1]["action"] == "withdrawn"
    assert recs[-1]["correction_id"] == id3