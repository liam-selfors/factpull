# hotdocs-criterion: sha256:4ab7fbf09e3faa5b5afba800e8fd387dec16c98a2761a3048f09e2019d82a2e8
import json
import os

import pytest

import fact_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


R1 = {
    "run_id": "r1",
    "kind": "extract",
    "source_id": "s",
    "content_hash": "h",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "d",
    "started_at": "2026-12-09T10:00:00Z",
}

FACT = {
    "kind": "entity",
    "entity_type": "company",
    "entity_name": "Acme",
    "attribute": None,
    "value": None,
    "value_type": None,
    "target_type": None,
    "target_name": None,
    "relation": None,
    "evidence": {"source_id": "s", "quote": "Acme", "confidence": 1.0},
}

O1 = {
    "observation_id": "o1",
    "run_id": "r1",
    "claim_key": "entity|company|acme",
    "fact": FACT,
    "message_id": None,
}

O2 = {
    "observation_id": "o2",
    "run_id": "r1",
    "claim_key": "entity|company|acme",
    "fact": dict(FACT, entity_name="ACME"),
    "message_id": None,
}

E1 = {
    "event_id": "e1",
    "at": "2026-12-09T10:00:01Z",
    "discrepancy_id": "x1",
    "action": "opened",
    "actor": "rule:test",
    "note": None,
    "value": None,
    "fingerprint": None,
}


def test_append_dedupes_runs_and_observations_and_keeps_all_events(tmp_path):
    led = os.path.join(str(tmp_path), "led")
    fact_ledger.append(led, [R1], [O1, O2], [E1])
    fact_ledger.append(led, [R1], [O2], [E1])

    ledger = fact_ledger.read(led)
    assert list(field(ledger, "runs")) == [R1]
    assert list(field(ledger, "observations")) == [O1, O2]
    assert list(field(ledger, "events")) == [E1, E1]

    if hasattr(fact_ledger, "Ledger"):
        expected = fact_ledger.Ledger(runs=[R1], observations=[O1, O2], events=[E1, E1])
        assert ledger == expected

    with open(os.path.join(led, "runs.jsonl"), "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    assert content == json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n"


def test_read_raises_naming_file_and_line_for_non_object_line(tmp_path):
    led = tmp_path / "led"
    led.mkdir()
    valid = json.dumps(O1, ensure_ascii=False, sort_keys=True)
    (led / "observations.jsonl").write_text(valid + "\n" + "\n" + "oops" + "\n", encoding="utf-8")

    with pytest.raises(fact_ledger.LedgerError) as excinfo:
        fact_ledger.read(str(led))
    message = str(excinfo.value)
    assert "observations.jsonl" in message
    assert "3" in message


def test_read_missing_directory_returns_empty_ledger(tmp_path):
    missing = os.path.join(str(tmp_path), "does-not-exist")
    ledger = fact_ledger.read(missing)
    assert list(field(ledger, "runs")) == []
    assert list(field(ledger, "observations")) == []
    assert list(field(ledger, "events")) == []
    if hasattr(fact_ledger, "Ledger"):
        assert ledger == fact_ledger.Ledger(runs=[], observations=[], events=[])