# hotdocs-criterion: sha256:4df5f023fe0e49bcb7ace8380ced5b5e78825d62f5b4b9944f85230e3835aeac
import hashlib
import io
import json
import sys

import duckdb

import discrepancy_task


NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run ("
            "run_id VARCHAR, kind VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model VARCHAR, prompt_version VARCHAR, pass_no BIGINT, "
            "output_digest VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('ra', 'extract', 'a.eml', 'ha', 'm', 'p', 1, 'da', TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('rb', 'extract', 'b.eml', 'hb', 'm', 'p', 1, 'db', TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('oa', 'ra', 'attribute|contract|alder|value', 'a.eml', 'm1', 'attribute', 'contract', "
            "'Alder', 'value', '1000', 'Alder is 1,000.', 'c0'), "
            "('ob', 'rb', 'attribute|contract|alder|value', 'b.eml', 'm2', 'attribute', 'contract', "
            "'Alder', 'value', '10,000', 'The Alder contract is 10,000.', 'c1')"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.message VALUES ('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')"
        )
    finally:
        con.close()
    return w


def _records(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_ac_dtask_006_correct_statement(tmp_path, capsys, monkeypatch):
    w = _make_workspace(tmp_path)
    ws = str(w)
    actor = discrepancy_task.default_actor()

    # First correction
    argv = ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", ws]
    rc = discrepancy_task.main(list(argv), now=NOW)
    out = capsys.readouterr()
    assert rc == 0, out.err
    recs = _records(w)
    assert len(recs) == 1
    rec = recs[0]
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
    assert rec["actor"] == actor
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["action"] == "corrected"
    assert rec["target"] == target
    first_id = rec["correction_id"]
    assert first_id == _correction_id(target, "source_wrong", "1000", actor)
    assert out.out == (
        "Recorded source_wrong " + first_id
        + ': b.eml "The Alder contract is 10,000." now reads 1000. The next build applies it.\n'
    )

    # Same call again
    discrepancy_task.main(list(argv), now=NOW)
    out = capsys.readouterr()
    assert out.out == "Already recorded: " + first_id + ".\n"
    assert len(_records(w)) == 1

    # Ambiguous
    before = (w / ".factpull" / "ledger" / "corrections.jsonl").read_bytes()
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert (w / ".factpull" / "ledger" / "corrections.jsonl").read_bytes() == before
    lines = out.out.splitlines()
    assert len(lines) == 3, out.out
    assert lines[0].startswith("oa  ")
    for part in ("a.eml", "ann", "2026-01-05", '"Alder is 1,000."'):
        assert part in lines[0]
    assert lines[1].startswith("ob  ")
    for part in ("b.eml", "bo", "2026-01-07", '"The Alder contract is 10,000."'):
        assert part in lines[1]
    assert lines[2].startswith("Name one: factpull correct --id oa ...")

    # Replace with another value
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", ws]
    )
    capsys.readouterr()
    assert rc == 0
    recs = _records(w)
    assert len(recs) == 3
    assert recs[1]["action"] == "withdrawn"
    assert recs[1]["correction_id"] == first_id
    assert recs[2]["action"] == "corrected"
    assert recs[2]["value"] == "1500"

    # Not found
    rc = discrepancy_task.main(
        ["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == 'factpull: no statement of value for "Aldr"; closest: Alder\n'
    assert len(_records(w)) == 3

    # Ask chooses 3
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "--note", "x", "--workspace", ws], ask=lambda q: "3"
    )
    capsys.readouterr()
    assert rc == 0
    recs = _records(w)
    last = recs[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "not_a_fact"
    assert last["value"] is None
    naf_id = last["correction_id"]
    count = len(recs)

    # No way to ask
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    rc = discrepancy_task.main(["correct", "--id", "ob", "--note", "x", "--workspace", ws], ask=None)
    out = capsys.readouterr()
    assert rc == 3
    assert out.err.startswith("factpull: say what is wrong: --source-wrong VALUE")
    assert len(_records(w)) == count

    # Withdraw
    rc = discrepancy_task.main(["correct", "--withdraw", naf_id, "--note", "wrong one", "--workspace", ws])
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == "Withdrew " + naf_id + ". The next build uses the statement as stated.\n"
    recs = _records(w)
    assert len(recs) == count + 1
    assert recs[-1]["action"] == "withdrawn"
    assert recs[-1]["correction_id"] == naf_id