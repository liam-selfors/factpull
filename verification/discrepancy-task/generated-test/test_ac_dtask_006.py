# hotdocs-criterion: sha256:8bf61ce85312317eb39ef4b852d0659742675f9f72ba334941fca5b3342b4285
import hashlib
import io
import json
import sys
from pathlib import Path

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def expected_correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def read_records(ledger_dir):
    path = Path(ledger_dir) / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True)
    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, "
            "started_at TIMESTAMPTZ)"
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
    return str(w), str(ledger_dir)


def test_ac_dtask_006_correct_statements(tmp_path, capsys, monkeypatch):
    w, ledger_dir = build_workspace(tmp_path)
    root = tool_root()
    actor = discrepancy_task.default_actor()

    # First correction
    argv1 = ["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w]
    capsys.readouterr()
    rc = discrepancy_task.main(argv1, repo_root=root, now="2026-12-26T10:00:00Z")
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger_dir)
    assert len(records) == 1
    rec = records[0]
    target = {"kind": "statement", "source_id": "b.eml", "claim_id": "c1", "message_id": "m2",
              "stated_value": "10,000", "quote": "The Alder contract is 10,000."}
    assert rec["actor"] == actor
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == target
    assert rec["action"] == "corrected"
    assert rec["at"] == "2026-12-26T10:00:00Z"
    assert rec["note"] == "per invoice"
    first_id = rec["correction_id"]
    assert first_id == expected_correction_id(target, "source_wrong", "1000", actor)
    assert out.out == (
        "Recorded source_wrong " + first_id
        + ': b.eml "The Alder contract is 10,000." now reads 1000. The next build applies it.\n'
    )

    # Same call again
    rc = discrepancy_task.main(argv1, repo_root=root, now="2026-12-26T10:00:00Z")
    out = capsys.readouterr()
    assert out.out == "Already recorded: " + first_id + ".\n"
    assert len(read_records(ledger_dir)) == 1

    # Ambiguous: two statements
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", w],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert len(read_records(ledger_dir)) == 1
    lines = out.out.splitlines()
    assert len(lines) == 3, out.out
    assert lines[0].startswith("oa  a.eml  ann  ")
    assert "2026-01-05" in lines[0]
    assert '"Alder is 1,000."' in lines[0]
    assert lines[1].startswith("ob  b.eml  bo  ")
    assert "2026-01-07" in lines[1]
    assert '"The Alder contract is 10,000."' in lines[1]
    assert lines[2] == "Name one: factpull correct --id oa ..."
    assert out.out.endswith("\n")

    # Replace by --id with another value
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w],
        repo_root=root, now="2026-12-26T10:05:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger_dir)
    assert len(records) == 3
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == first_id
    assert records[2]["action"] == "corrected"
    assert records[2]["value"] == "1500"
    assert records[2]["verb"] == "source_wrong"
    assert records[2]["target"] == target

    # Not found
    rc = discrepancy_task.main(
        ["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", w],
        repo_root=root, now="2026-12-26T10:06:00Z",
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == 'factpull: no statement of value for "Aldr"; closest: Alder\n'
    assert len(read_records(ledger_dir)) == 3

    # Ask chooses 3
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "--note", "x", "--workspace", w],
        repo_root=root, now="2026-12-26T10:07:00Z", ask=lambda q: "3",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_records(ledger_dir)
    assert len(records) > 3
    last = records[-1]
    assert last["action"] == "corrected"
    assert last["verb"] == "not_a_fact"
    assert last["value"] is None
    naf_id = last["correction_id"]
    count = len(records)

    # No way to ask
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "--note", "x", "--workspace", w],
        repo_root=root, now="2026-12-26T10:08:00Z", ask=None,
    )
    out = capsys.readouterr()
    assert rc == 3
    assert out.err.startswith("factpull: say what is wrong: --source-wrong VALUE")
    assert len(read_records(ledger_dir)) == count

    # Withdraw
    rc = discrepancy_task.main(
        ["correct", "--withdraw", naf_id, "--note", "wrong one", "--workspace", w],
        repo_root=root, now="2026-12-26T10:09:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Withdrew " + naf_id + ". The next build uses the statement as stated.\n"
    records = read_records(ledger_dir)
    assert len(records) == count + 1
    assert records[-1]["action"] == "withdrawn"
    assert records[-1]["correction_id"] == naf_id