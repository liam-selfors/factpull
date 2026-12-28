# hotdocs-criterion: sha256:71d7a73819c13fc389ed694de312486b5bbe55fd9aa4e1911caf475eff21fa3f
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


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def detector_discrepancy_id(kind, claim_key):
    return sha16(kind + "|" + claim_key)


D = detector_discrepancy_id("value_conflict", CLAIM_KEY)


def make_event(action, at, actor, value, fingerprint):
    return {
        "event_id": sha16(D + "|" + action + "|" + at),
        "at": at,
        "discrepancy_id": D,
        "action": action,
        "actor": actor,
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def make_workspace(tmp_path, events):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no INTEGER, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            ["rb", "b.eml", 1, "2026-12-20 10:00:00+00"],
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
                "ob",
                "rb",
                CLAIM_KEY,
                "b.eml",
                "m2",
                "attribute",
                "contract",
                "Alder",
                "value",
                "10,000",
                "The Alder contract is 10,000.",
                "c1",
            ],
        )
    finally:
        con.close()
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    with open(ledger / "audit.jsonl", "w", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n")
    return w, ledger


def read_audit(ledger):
    path = ledger / "audit.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def read_corrections(ledger):
    path = ledger / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def run_correct(w):
    return discrepancy_task.main(
        [
            "correct",
            "Alder",
            "value",
            "1000",
            "--source-wrong",
            "--note",
            "per invoice",
            "--actor",
            "person:bo",
            "--workspace",
            str(w),
        ],
        now=NOW,
    )


OPENED = make_event("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000")


def test_correction_reopens_decision_resting_on_statement(tmp_path, capsys):
    resolved = make_event("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000")
    w, ledger = make_workspace(tmp_path, [OPENED, resolved])
    before = read_audit(ledger)

    rc = run_correct(w)
    out = capsys.readouterr().out

    assert rc == 0
    after = read_audit(ledger)
    assert after[: len(before)] == before
    new = after[len(before):]
    assert len(new) == 1

    corrections = read_corrections(ledger)
    corrected = [r for r in corrections if r.get("action") == "corrected"]
    assert len(corrected) >= 1
    cid = corrected[-1]["correction_id"]

    expected = {
        "event_id": discrepancy_task.event_id(D, "reopened", NOW),
        "at": NOW,
        "discrepancy_id": D,
        "action": "reopened",
        "actor": "person:bo",
        "note": "corrected: " + cid,
        "value": None,
        "fingerprint": "1000|10000",
    }
    assert new[0] == expected
    assert expected["event_id"] == sha16(D + "|reopened|" + NOW)

    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[1] == "The decision that the value is 10000 no longer counts."


def test_decision_not_resting_on_statement_is_not_reopened(tmp_path, capsys):
    resolved = make_event("resolved", "2026-12-21T10:00:00Z", "person:ann", "1000", "1000|10000")
    w, ledger = make_workspace(tmp_path, [OPENED, resolved])
    before = read_audit(ledger)

    rc = run_correct(w)
    out = capsys.readouterr().out

    assert rc == 0
    after = read_audit(ledger)
    assert after == before
    assert len(out.splitlines()) == 1


def test_already_reopened_decision_is_not_reopened_again(tmp_path, capsys):
    resolved = make_event("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000")
    reopened = make_event("reopened", "2026-12-22T10:00:00Z", "person:ann", None, "1000|10000")
    w, ledger = make_workspace(tmp_path, [OPENED, resolved, reopened])
    before = read_audit(ledger)

    rc = run_correct(w)
    capsys.readouterr()

    assert rc == 0
    after = read_audit(ledger)
    assert after == before