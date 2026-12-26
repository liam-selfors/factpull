# hotdocs-criterion: sha256:599e40639fb0abf9d14466852c88d4bb5d8867085416dd319cbcdf085c942c6e
import hashlib
import json
import os
from pathlib import Path

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read_events(ledger_dir):
    path = Path(ledger_dir) / "audit.jsonl"
    if not path.is_file():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))
    return events


def _append_event(ledger_dir, event):
    os.makedirs(ledger_dir, exist_ok=True)
    path = Path(ledger_dir) / "audit.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def _build_workspace(tmp_path):
    import duckdb

    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text('[output]\nduckdb_path = "factpull.duckdb"\n', encoding="utf-8")
    db = str(w / "factpull.duckdb")
    con = duckdb.connect(db)
    con.execute(
        "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
        "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
        "support BIGINT, runs BIGINT)"
    )
    con.execute(
        "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ["k1", "attribute", "decision", "Case", "material", None, "plastic", 2, 2],
    )
    con.execute(
        "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ["k2", "entity", "risk", "Yellow", None, None, "true", 1, 2],
    )
    con.execute(
        "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
        "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
        "opened_at TIMESTAMPTZ)"
    )
    con.execute(
        "INSERT INTO main.discrepancy VALUES ('d1', 'value_conflict', 'k1', 'open', "
        "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00')"
    )
    con.execute(
        "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
        "'true', 'a.vtt', 'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 09:00:00+00')"
    )
    con.execute(
        "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', "
        "'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
    )
    con.execute(
        "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
        "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
    )
    for row in [
        ["o1", "a.vtt", "a.vtt#3", "chars 0-7", "Plastic.", 0.9],
        ["o2", "b.docx", None, "chars 5-11", "rubber", 0.8],
        ["o3", "a.vtt", "a.vtt#9", "chars 9-15", "yellow", 0.6],
    ]:
        con.execute("INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?)", row)
    con.execute("CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)")
    for row in [["d1", "o2"], ["d1", "o1"], ["d2", "o3"], ["d3", "o1"]]:
        con.execute("INSERT INTO main.discrepancy_observation VALUES (?, ?)", row)
    con.close()
    return w


def test_resolve_appends_one_audit_event(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)
    ledger_dir = str(w / ".factpull" / "ledger")
    assert not (w / ".factpull" / "ledger").exists()

    # --value
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", str(w)],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"

    expected_id = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id

    events = _read_events(ledger_dir)
    assert events == [
        {
            "event_id": expected_id,
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": "d1",
            "action": "resolved",
            "actor": discrepancy_task.default_actor(),
            "note": "meeting is final",
            "value": "plastic",
            "fingerprint": "plastic|rubber",
        }
    ]

    # The ledger also holds an "opened" event for d2 with fingerprint "true|x"
    _append_event(
        ledger_dir,
        {
            "event_id": hashlib.sha256("d2|opened|2026-12-20T09:00:00Z".encode("utf-8")).hexdigest()[:16],
            "at": "2026-12-20T09:00:00Z",
            "discrepancy_id": "d2",
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "true|x",
        },
    )
    before = len(_read_events(ledger_dir))

    # --accept with --actor
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", str(w)],
        repo_root=repo_root,
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = _read_events(ledger_dir)
    assert len(events) == before + 1
    last = events[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"

    # --reopen with the ID after the options
    rc = discrepancy_task.main(
        ["resolve", "--workspace", str(w), "--reopen", "d2"],
        repo_root=repo_root,
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = _read_events(ledger_dir)
    assert len(events) == before + 2
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "reopened"

    # Unknown discrepancy
    count = len(events)
    rc = discrepancy_task.main(
        ["resolve", "d9", "--reopen", "--workspace", str(w)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    events = _read_events(ledger_dir)
    assert len(events) == count