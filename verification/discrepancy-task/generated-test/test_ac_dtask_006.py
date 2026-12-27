# hotdocs-criterion: sha256:2728be57dbac5664eca15cff5305ee3e5c787bbedee52872fc7ae7126faee328
import hashlib
import io
import json
import os
import sys

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def corr_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read_records(ledger_dir):
    path = os.path.join(ledger_dir, "corrections.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "started_at TIMESTAMPTZ, content_hash VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('ra', 'a.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00', NULL), "
            "('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00', NULL)"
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
    return str(w), str(ledger)


def test_ac_dtask_006_correct_statement_lifecycle(tmp_path, capsys, monkeypatch):
    w, ledger = build_workspace(tmp_path)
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

    # First correction
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger)
    assert len(records) == 1
    rec = records[0]
    id1 = corr_id(target, "source_wrong", "1000", actor)
    assert rec["actor"] == actor
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == target
    assert rec["action"] == "corrected"
    assert rec["correction_id"] == id1
    assert out.out == (
        "Recorded source_wrong " + id1 + ': b.eml "The Alder contract is 10,000." now reads 1000. '
        "The next build applies it.\n"
    )

    # Same call again
    discrepancy_task.main(
        ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert out.out == "Already recorded: " + id1 + ".\n"
    assert len(read_records(ledger)) == 1

    # Ambiguous: two statements
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert len(read_records(ledger)) == 1
    lines = out.out.splitlines()
    oa_lines = [i for i, l in enumerate(lines) if l.startswith("oa")]
    ob_lines = [i for i, l in enumerate(lines) if l.startswith("ob")]
    assert oa_lines and ob_lines
    oa_line = lines[oa_lines[0]]
    ob_line = lines[ob_lines[0]]
    for part in ("a.eml", "ann", "2026-01-05", '"Alder is 1,000."'):
        assert part in oa_line
    for part in ("b.eml", "bo", "2026-01-07", '"The Alder contract is 10,000."'):
        assert part in ob_line
    assert oa_lines[0] < ob_lines[0]
    name_idx = [i for i, l in enumerate(lines) if l.startswith("Name one: factpull correct --id oa")]
    assert name_idx
    assert name_idx[0] > ob_lines[0]

    # Replace with another value for the same statement
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger)
    assert len(records) == 3
    id2 = corr_id(target, "source_wrong", "1500", actor)
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == id1
    assert records[2]["action"] == "corrected"
    assert records[2]["value"] == "1500"
    assert records[2]["correction_id"] == id2

    # Not found, with closest name
    rc = discrepancy_task.main(
        ["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == 'factpull: no statement of value for "Aldr"; closest: Alder\n'
    assert len(read_records(ledger)) == 3

    # Asked: answer 3 -> not_a_fact
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=lambda q: "3"
    )
    out = capsys.readouterr()
    records = read_records(ledger)
    last = records[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "not_a_fact"
    assert last["value"] is None
    id3 = corr_id(target, "not_a_fact", None, actor)
    assert last["correction_id"] == id3
    count = len(records)

    # No way to ask
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    rc = discrepancy_task.main(["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=None)
    out = capsys.readouterr()
    assert rc == 3
    assert len(read_records(ledger)) == count
    assert out.err.startswith("factpull: say what is wrong: --source-wrong VALUE")

    # Withdraw
    rc = discrepancy_task.main(
        ["correct", "--withdraw", id3, "--note", "wrong one", "--workspace", w]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Withdrew " + id3 + ". The next build uses the statement as stated.\n"
    records = read_records(ledger)
    assert len(records) == count + 1
    assert records[-1]["action"] == "withdrawn"
    assert records[-1]["correction_id"] == id3