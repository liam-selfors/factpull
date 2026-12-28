# hotdocs-criterion: sha256:f73399544904378688d0119fe50a30d93592b03ba55a8ad7f2b27c75337b383b
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


CLAIM_KEY = "attribute|contract|alder|value"
NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def _event_id(discrepancy_id, action, at):
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


D = _discrepancy_id("value_conflict", CLAIM_KEY)


def _event(action, at, actor, value, fingerprint):
    return {
        "event_id": _event_id(D, action, at),
        "at": at,
        "discrepancy_id": D,
        "action": action,
        "actor": actor,
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def _make_workspace(root, events):
    w = os.path.join(str(root), "ws")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")
    db_path = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, pass_no INTEGER, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES ('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                "ob", "rb", CLAIM_KEY, "b.eml", "m2", "attribute", "contract", "Alder",
                "value", "10,000", "The Alder contract is 10,000.", "c1",
            ],
        )
    finally:
        con.close()
    ledger_dir = os.path.join(w, ".factpull", "ledger")
    os.makedirs(ledger_dir)
    audit = os.path.join(ledger_dir, "audit.jsonl")
    with open(audit, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
    return w, ledger_dir, audit


def _read_lines(path):
    with open(path, encoding="utf-8") as f:
        return [line for line in f.read().splitlines() if line.strip()]


def _call(w):
    return discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice",
         "--actor", "person:bo", "--workspace", w],
        now=NOW,
    )


def _base_events(resolved_value):
    return [
        _event("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000"),
        _event("resolved", "2026-12-21T10:00:00Z", "person:ann", resolved_value, "1000|10000"),
    ]


def test_correction_reopens_decision_resting_on_statement(tmp_path, capsys):
    w, ledger_dir, audit = _make_workspace(tmp_path, _base_events("10000"))
    before = _read_lines(audit)
    capsys.readouterr()

    rc = _call(w)
    out = capsys.readouterr().out

    assert rc == 0
    after = _read_lines(audit)
    assert after[: len(before)] == before
    new = after[len(before):]
    assert len(new) == 1
    event = json.loads(new[0])

    corrections = [
        json.loads(line)
        for line in _read_lines(os.path.join(ledger_dir, "corrections.jsonl"))
    ]
    corrected = [r for r in corrections if r.get("action") == "corrected"]
    assert len(corrected) == 1
    cid = corrected[0]["correction_id"]

    assert event == {
        "event_id": _event_id(D, "reopened", NOW),
        "at": NOW,
        "discrepancy_id": D,
        "action": "reopened",
        "actor": "person:bo",
        "note": "corrected: " + cid,
        "value": None,
        "fingerprint": "1000|10000",
    }
    assert event["event_id"] == discrepancy_task.event_id(D, "reopened", NOW)

    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[1] == "The decision that the value is 10000 no longer counts."


def test_decision_not_resting_on_statement_is_not_reopened(tmp_path, capsys):
    w, ledger_dir, audit = _make_workspace(tmp_path, _base_events("1000"))
    before = _read_lines(audit)
    capsys.readouterr()

    rc = _call(w)
    out = capsys.readouterr().out

    assert rc == 0
    assert _read_lines(audit) == before
    assert len(out.splitlines()) == 1


def test_already_reopened_decision_gains_no_event(tmp_path, capsys):
    events = _base_events("10000") + [
        _event("reopened", "2026-12-22T10:00:00Z", "person:ann", None, "1000|10000"),
    ]
    w, ledger_dir, audit = _make_workspace(tmp_path, events)
    before = _read_lines(audit)
    capsys.readouterr()

    _call(w)
    capsys.readouterr()

    assert _read_lines(audit) == before