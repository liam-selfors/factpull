# hotdocs-criterion: sha256:c8c63be65a7e3c197869b191087cc071fdb580ac04422694c4ea47025ce57811
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _make_workspace(tmp_path):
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
            "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', "
            "CAST('2026-12-20 10:00:00+00' AS TIMESTAMPTZ))"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "CAST('2026-12-20 09:00:00+00' AS TIMESTAMPTZ))"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', "
            "'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES ('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES ('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES ('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        for d, o in [("d1", "o2"), ("d1", "o1"), ("d2", "o3"), ("d3", "o1")]:
            con.execute("INSERT INTO main.discrepancy_observation VALUES (?, ?)", [d, o])
    finally:
        con.close()
    return str(w)


def _ledger_dir(w):
    return os.path.join(w, ".factpull", "ledger")


def _events(w):
    path = os.path.join(_ledger_dir(w), "audit.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _append_event(w, event):
    d = _ledger_dir(w)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "audit.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


EVENT_KEYS = {"event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint"}


def _resolve_d1(w, capsys):
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", w],
        now="2026-12-20T12:00:00Z",
    )
    return rc, capsys.readouterr()


def test_event_id_is_sha256_prefix():
    expected = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected


def test_resolve_value_appends_one_event(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    assert not os.path.exists(_ledger_dir(w))
    rc, out = _resolve_d1(w, capsys)
    assert rc == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"
    events = _events(w)
    expected = {
        "event_id": _sha16("d1|resolved|2026-12-20T12:00:00Z"),
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": "d1",
        "action": "resolved",
        "actor": discrepancy_task.default_actor(),
        "note": "meeting is final",
        "value": "plastic",
        "fingerprint": "plastic|rubber",
    }
    assert events == [expected]
    assert set(events[0].keys()) == EVENT_KEYS
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected["event_id"]


def test_resolve_accept_reopen_and_unknown(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    rc, out = _resolve_d1(w, capsys)
    assert rc == 0, out.err

    _append_event(w, {
        "event_id": _sha16("d2|opened|2026-12-20T09:00:00Z"),
        "at": "2026-12-20T09:00:00Z",
        "discrepancy_id": "d2",
        "action": "opened",
        "actor": "rule:detector",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    })
    before = len(_events(w))

    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", w],
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded accepted for d2. The next build applies it.\n"
    events = _events(w)
    assert len(events) == before + 1
    last = events[-1]
    assert set(last.keys()) == EVENT_KEYS
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"
    assert last["at"] == "2026-12-20T13:00:00Z"
    assert last["event_id"] == _sha16("d2|accepted|2026-12-20T13:00:00Z")

    before = len(events)
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "--workspace", w, "--reopen", "d2"],
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = _events(w)
    assert len(events) == before + 1
    last = events[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "reopened"

    before = len(events)
    capsys.readouterr()
    rc = discrepancy_task.main(["resolve", "d9", "--reopen", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    assert out.out == ""
    assert len(_events(w)) == before