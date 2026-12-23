# hotdocs-criterion: sha256:d7c7814680145dc7b9cbfec1942d4d13ec728f5d97cae532248e0572350d364e
import json
import os
import time

import pytest

import fact_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(entity_name, attribute, value):
    return {
        "kind": "attribute",
        "entity_type": "person",
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "notes/a.txt",
            "location": {"start": 0, "end": 4},
            "quote": value,
            "confidence": 0.9,
        },
    }


def make_run(source_id, pass_no, digest):
    rid = fact_ledger.run_id(source_id, "c" * 64, "model-x", "v1", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": "c" * 64,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": "2026-01-01T00:00:00Z",
    }


def make_obs(run, fact, message_id):
    rid = run["run_id"]
    return {
        "observation_id": fact_ledger.observation_id(rid, fact),
        "run_id": rid,
        "claim_key": fact_ledger.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def make_event(event_id, action, note):
    return {
        "event_id": event_id,
        "at": "2026-01-02T00:00:00Z",
        "discrepancy_id": "d-1",
        "action": action,
        "actor": "rule:conflict",
        "note": note,
        "value": None,
        "fingerprint": None,
    }


def read_bytes(ledger_dir):
    return {
        name: (ledger_dir / name).read_bytes() for name in fact_ledger.FILES
    }


def mtimes(ledger_dir):
    return {
        name: os.stat(ledger_dir / name).st_mtime_ns for name in fact_ledger.FILES
    }


def without_line(data, key, record_id):
    lines = data.decode("utf-8").splitlines(keepends=True)
    kept = []
    removed = 0
    for line in lines:
        if line.strip() and json.loads(line).get(key) == record_id:
            removed += 1
            continue
        kept.append(line)
    assert removed == 1
    return "".join(kept).encode("utf-8")


def test_ac_led_004(tmp_path):
    ledger_dir = tmp_path / "ledger"

    r1 = make_run("notes/a.txt", 1, "d1")
    r2 = make_run("notes/b.txt", 1, "d2")
    o1 = make_obs(r1, make_fact("Ann", "role", "engineer"), "m1")
    o2 = make_obs(r1, make_fact("Zoë", "role", "manager"), "m2")
    o3 = make_obs(r2, make_fact("Bob", "city", "Oslo"), "m3")
    e1 = make_event("ev-1", "opened", "first")
    e2 = make_event("ev-2", "closed", "second")

    fact_ledger.append(str(ledger_dir), [r1, r2], [o1, o2, o3], [e1, e2])
    original = read_bytes(ledger_dir)
    assert "Zoë".encode("utf-8") in original["observations.jsonl"]

    result = fact_ledger.remove(
        str(ledger_dir), {o2["observation_id"]}, {e2["event_id"]}
    )
    assert tuple(result) == (1, 1)

    after = read_bytes(ledger_dir)
    assert after["observations.jsonl"] == without_line(
        original["observations.jsonl"], "observation_id", o2["observation_id"]
    )
    assert after["audit.jsonl"] == without_line(
        original["audit.jsonl"], "event_id", e2["event_id"]
    )
    assert after["runs.jsonl"] == original["runs.jsonl"]
    assert [p.name for p in ledger_dir.iterdir() if p.name.endswith(".tmp")] == []

    ledger = fact_ledger.read(str(ledger_dir))
    assert list(field(ledger, "runs")) == [r1, r2]
    assert list(field(ledger, "observations")) == [o1, o3]
    assert list(field(ledger, "events")) == [e1]

    # No-op removal changes nothing.
    before_bytes = read_bytes(ledger_dir)
    before_mtimes = mtimes(ledger_dir)
    time.sleep(0.05)
    result = fact_ledger.remove(str(ledger_dir), {"nope"}, set())
    assert tuple(result) == (0, 0)
    assert read_bytes(ledger_dir) == before_bytes
    assert mtimes(ledger_dir) == before_mtimes

    # A broken line makes remove fail before changing anything.
    with open(ledger_dir / "observations.jsonl", "ab") as handle:
        handle.write(b"{broken\n")
    broken_bytes = read_bytes(ledger_dir)
    with pytest.raises(fact_ledger.LedgerError):
        fact_ledger.remove(str(ledger_dir), {o1["observation_id"]}, set())
    assert read_bytes(ledger_dir) == broken_bytes