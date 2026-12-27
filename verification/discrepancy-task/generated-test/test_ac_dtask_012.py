# hotdocs-criterion: sha256:15878c01cb43661a9ae9fd58d569f6c6641279d2566b5b357e613a1329d9e559
import hashlib
import json
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


CLAIM_KEY = "attribute|contract|alder|value"
NOW = "2026-12-26T10:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


D = discrepancy_id("value_conflict", CLAIM_KEY)


def _event_id(did, action, at):
    return hashlib.sha256((did + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def _build_workspace(tmp_path, events):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no INTEGER, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "quote VARCHAR, claim_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                "ob", "rb", CLAIM_KEY, "b.eml", "m2", "attribute", "contract",
                "Alder", "value", "10,000", "The Alder contract is 10,000.", "c1",
            ],
        )
        # An empty discrepancy table, so the database reads as a built one.
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, observed_values VARCHAR, source_ids VARCHAR, "
            "suggested_check VARCHAR, opened_at TIMESTAMPTZ, support INTEGER, runs INTEGER)"
        )
    finally:
        con.close()
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    with open(ledger / "audit.jsonl", "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
    return w, ledger


def _ev(action, at, actor, value, fingerprint, note=None):
    return {
        "event_id": _event_id(D, action, at),
        "at": at,
        "discrepancy_id": D,
        "action": action,
        "actor": actor,
        "note": note,
        "value": value,
        "fingerprint": fingerprint,
    }


def _read_lines(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _run(w):
    return discrepancy_task.main(
        [
            "correct", "Alder", "value", "1000", "--source-wrong",
            "--note", "per invoice", "--actor", "person:bo",
            "--workspace", str(w),
        ],
        now=NOW,
    )


def test_correction_reopens_resolution_resting_on_statement(tmp_path, capsys):
    events = [
        _ev("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000"),
        _ev("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000"),
    ]
    w, ledger = _build_workspace(tmp_path, events)
    before = _read_lines(ledger / "audit.jsonl")

    rc = _run(w)
    out = capsys.readouterr().out

    assert rc == 0
    corrections = _read_lines(ledger / "corrections.jsonl")
    recorded = [r for r in corrections if r["action"] == "corrected"]
    assert len(recorded) == 1
    cid = recorded[0]["correction_id"]

    after = _read_lines(ledger / "audit.jsonl")
    assert after[: len(before)] == before
    new = after[len(before):]
    assert len(new) == 1
    assert new[0] == {
        "event_id": discrepancy_task.event_id(D, "reopened", NOW),
        "at": NOW,
        "discrepancy_id": D,
        "action": "reopened",
        "actor": "person:bo",
        "note": "corrected: " + cid,
        "value": None,
        "fingerprint": "1000|10000",
    }

    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[1] == "The decision that the value is 10000 no longer counts."


def test_resolution_to_corrected_value_is_not_reopened(tmp_path, capsys):
    events = [
        _ev("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000"),
        _ev("resolved", "2026-12-21T10:00:00Z", "person:ann", "1000", "1000|10000"),
    ]
    w, ledger = _build_workspace(tmp_path, events)
    before = _read_lines(ledger / "audit.jsonl")

    rc = _run(w)
    out = capsys.readouterr().out

    assert rc == 0
    after = _read_lines(ledger / "audit.jsonl")
    assert after == before
    assert len(out.splitlines()) == 1


def test_already_reopened_resolution_gets_no_event(tmp_path, capsys):
    events = [
        _ev("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000"),
        _ev("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000"),
        _ev("reopened", "2026-12-22T10:00:00Z", "rule:detector", None, "1000|10000"),
    ]
    w, ledger = _build_workspace(tmp_path, events)
    before = _read_lines(ledger / "audit.jsonl")

    rc = _run(w)
    capsys.readouterr()

    assert rc == 0
    after = _read_lines(ledger / "audit.jsonl")
    assert after == before