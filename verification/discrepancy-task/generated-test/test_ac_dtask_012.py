# hotdocs-criterion: sha256:afdc1730e1e5949ad78e8d0629b6568459c9c687b2cb77c1ccd6d4bbab0bd5f2
import hashlib
import json
import os

import duckdb

import discrepancy_task


CLAIM_KEY = "attribute|contract|alder|value"
NOW = "2026-12-26T10:00:00Z"


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _event_id(discrepancy_id, action, at):
    return _sha16(discrepancy_id + "|" + action + "|" + at)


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


def _build_workspace(tmp_path, events):
    w = tmp_path / "w"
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
                "ob", "rb", CLAIM_KEY, "b.eml", "m2", "attribute", "contract",
                "Alder", "value", "10,000", "The Alder contract is 10,000.", "c1",
            ],
        )
    finally:
        con.close()
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True)
    with open(ledger_dir / "audit.jsonl", "w", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n")
    return str(w), ledger_dir


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _argv(w):
    return [
        "correct", "Alder", "value", "1000", "--source-wrong", "--note",
        "per invoice", "--actor", "person:bo", "--workspace", w,
    ]


OPENED = _event("opened", "2026-12-20T10:05:00Z", "rule:detector", None, "1000|10000")


def test_correction_reopens_resolution_resting_on_statement(tmp_path, capsys):
    resolved = _event("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000")
    w, ledger_dir = _build_workspace(tmp_path, [OPENED, resolved])
    before = _read_jsonl(ledger_dir / "audit.jsonl")

    rc = discrepancy_task.main(_argv(w), now=NOW)
    out = capsys.readouterr().out

    assert rc == 0

    records = _read_jsonl(ledger_dir / "corrections.jsonl")
    corrected = [r for r in records if r.get("action") == "corrected"]
    assert len(corrected) == 1
    cid = corrected[0]["correction_id"]

    after = _read_jsonl(ledger_dir / "audit.jsonl")
    assert after[: len(before)] == before
    added = after[len(before):]
    assert added == [
        {
            "event_id": _event_id(D, "reopened", NOW),
            "at": NOW,
            "discrepancy_id": D,
            "action": "reopened",
            "actor": "person:bo",
            "note": "corrected: " + cid,
            "value": None,
            "fingerprint": "1000|10000",
        }
    ]

    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[1] == "The decision that the value is 10000 no longer counts."


def test_correction_to_resolved_value_reopens_nothing(tmp_path, capsys):
    resolved = _event("resolved", "2026-12-21T10:00:00Z", "person:ann", "1000", "1000|10000")
    w, ledger_dir = _build_workspace(tmp_path, [OPENED, resolved])
    before = _read_jsonl(ledger_dir / "audit.jsonl")

    discrepancy_task.main(_argv(w), now=NOW)
    out = capsys.readouterr().out

    after = _read_jsonl(ledger_dir / "audit.jsonl")
    assert after == before
    assert len(out.splitlines()) == 1


def test_already_reopened_resolution_gets_no_event(tmp_path, capsys):
    resolved = _event("resolved", "2026-12-21T10:00:00Z", "person:ann", "10000", "1000|10000")
    reopened = _event("reopened", "2026-12-22T10:00:00Z", "rule:detector", None, "1000|10000")
    w, ledger_dir = _build_workspace(tmp_path, [OPENED, resolved, reopened])
    before = _read_jsonl(ledger_dir / "audit.jsonl")

    discrepancy_task.main(_argv(w), now=NOW)
    capsys.readouterr()

    after = _read_jsonl(ledger_dir / "audit.jsonl")
    assert after == before