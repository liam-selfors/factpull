# hotdocs-criterion: sha256:d3b4a5c1dd263897cdc54e2bfa60c376747c9946c28fb7be9f5f99f710ec3e35
import hashlib
import json
import os

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def read_events(ledger_dir):
    path = os.path.join(ledger_dir, "audit.jsonl")
    if not os.path.exists(path):
        return []
    events = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                events.append(json.loads(line))
    return events


def build_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.executemany(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ["k1", "attribute", "decision", "Case", "material", None, "plastic", 2, 2],
                ["k2", "entity", "risk", "Yellow", None, None, "true", 1, 2],
            ],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', "
            "TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9), "
            "('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8), "
            "('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy_observation VALUES "
            "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
        )
    finally:
        con.close()
    return w


def test_ac_dtask_004_resolve_appends_one_audit_event(tmp_path, capsys):
    w = build_workspace(tmp_path)
    ws = str(w)
    ledger_dir = os.path.join(ws, ".factpull", "ledger")
    assert not os.path.exists(ledger_dir)

    # event_id definition
    expected_id = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id

    # --value resolve
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", ws],
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"
    events = read_events(ledger_dir)
    assert events == [
        {
            "event_id": expected_id,
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": "d1",
            "action": "resolved",
            "actor": "person:cli",
            "note": "meeting is final",
            "value": "plastic",
            "fingerprint": "plastic|rubber",
        }
    ]

    # Ledger also holds an "opened" event for d2 with fingerprint "true|x"
    opened = {
        "event_id": hashlib.sha256("d2|opened|2026-12-20T12:30:00Z".encode("utf-8")).hexdigest()[:16],
        "at": "2026-12-20T12:30:00Z",
        "discrepancy_id": "d2",
        "action": "opened",
        "actor": "rule:detector",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    }
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(opened, ensure_ascii=False, sort_keys=True) + "\n")

    # --accept with --actor
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", ws],
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = read_events(ledger_dir)
    assert len(events) == 3
    last = events[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"

    # --reopen with ID after the options
    rc = discrepancy_task.main(
        ["resolve", "--workspace", ws, "--reopen", "d2"],
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = read_events(ledger_dir)
    assert len(events) == 4
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "reopened"

    # Unknown discrepancy id
    before = read_events(ledger_dir)
    rc = discrepancy_task.main(["resolve", "d9", "--reopen", "--workspace", ws])
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    assert out.out == ""
    assert read_events(ledger_dir) == before