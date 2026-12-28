# hotdocs-criterion: sha256:62ef058509304541ac45c05e19fb3c6ada0b97a6b1b78cdbbe5ec5468528a7b5
import hashlib
import io
import json
import sys
from pathlib import Path

import duckdb

import discrepancy_task


NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def expected_correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, started_at TIMESTAMPTZ)"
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
            ["oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute", "contract",
             "Alder", "value", "1000", "Alder is 1,000.", "c0"],
        )
        con.execute(
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract",
             "Alder", "value", "10,000", "The Alder contract is 10,000.", "c1"],
        )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES ('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')")
    finally:
        con.close()
    return w


def read_records(w):
    path = Path(w) / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def raw_ledger(w):
    path = Path(w) / ".factpull" / "ledger" / "corrections.jsonl"
    return path.read_bytes() if path.exists() else b""


def test_ac_dtask_006_correct_statement(tmp_path, capsys, monkeypatch):
    w = make_workspace(tmp_path)
    ws = str(w)
    actor = discrepancy_task.default_actor()
    capsys.readouterr()

    # First correction: oa already says 1000, so ob is the one statement.
    rc = discrepancy_task.main(
        ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", ws],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(w)
    assert len(records) == 1
    rec = records[0]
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
    assert rec["at"] == NOW
    first_id = rec["correction_id"]
    assert first_id == expected_correction_id(target, "source_wrong", "1000", actor)
    assert out.out == (
        "Recorded source_wrong " + first_id
        + ': b.eml "The Alder contract is 10,000." now reads 1000. The next build applies it.\n'
    )

    # The same call again.
    discrepancy_task.main(
        ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", ws],
        now=NOW,
    )
    out = capsys.readouterr()
    assert out.out == "Already recorded: " + first_id + ".\n"
    assert len(read_records(w)) == 1

    # Ambiguous: both statements differ from 1200.
    before = raw_ledger(w)
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert raw_ledger(w) == before
    lines = [ln for ln in out.out.splitlines() if ln.strip()]
    assert len(lines) >= 3
    assert lines[0].startswith("oa")
    for piece in ("a.eml", "ann", "2026-01-05", '"Alder is 1,000."'):
        assert piece in lines[0]
    assert lines[1].startswith("ob")
    for piece in ("b.eml", "bo", "2026-01-07", '"The Alder contract is 10,000."'):
        assert piece in lines[1]
    assert lines[-1].startswith("Name one: factpull correct --id oa ...")

    # Same actor, same statement, another value: replaces the first.
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(w)
    assert len(records) == 3
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == first_id
    assert records[2]["action"] == "corrected"
    assert records[2]["value"] == "1500"
    assert records[2]["verb"] == "source_wrong"

    # Name not found.
    before = raw_ledger(w)
    rc = discrepancy_task.main(
        ["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == 'factpull: no statement of value for "Aldr"; closest: Alder\n'
    assert raw_ledger(w) == before

    # No verb: ask answers 3.
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "--note", "x", "--workspace", ws], ask=lambda q: "3"
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(w)
    last = records[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "not_a_fact"
    assert last["value"] is None
    naf_id = last["correction_id"]
    assert naf_id == expected_correction_id(target, "not_a_fact", None, actor)

    # No verb, no way to ask.
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    before = raw_ledger(w)
    rc = discrepancy_task.main(["correct", "--id", "ob", "--note", "x", "--workspace", ws], ask=None)
    out = capsys.readouterr()
    assert rc == 3
    assert raw_ledger(w) == before
    assert out.err.startswith("factpull: say what is wrong: --source-wrong VALUE")

    # Withdraw the not_a_fact correction.
    rc = discrepancy_task.main(
        ["correct", "--withdraw", naf_id, "--note", "wrong one", "--workspace", ws]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Withdrew " + naf_id + ". The next build uses the statement as stated.\n"
    last = read_records(w)[-1]
    assert last["action"] == "withdrawn"
    assert last["correction_id"] == naf_id