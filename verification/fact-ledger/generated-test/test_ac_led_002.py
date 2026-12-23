# hotdocs-criterion: sha256:3d05abeb9e641aed8884c5a61334da919b4847884f2e0ff0b6e68ad4301bcab8
import json
from pathlib import Path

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
    "message_id": "msg-2",
}

E1 = {
    "event_id": "e1",
    "at": "2026-12-09T10:05:00Z",
    "discrepancy_id": "dx1",
    "action": "opened",
    "actor": "rule:conflict",
    "note": None,
    "value": None,
    "fingerprint": None,
}


def test_append_dedupes_runs_and_observations_and_keeps_all_events(tmp_path):
    led = tmp_path / "led"
    fact_ledger.append(str(led), [R1], [O1, O2], [E1])
    fact_ledger.append(str(led), [R1], [O2], [E1])

    result = fact_ledger.read(str(led))
    assert field(result, "runs") == [R1]
    assert field(result, "observations") == [O1, O2]
    assert field(result, "events") == [E1, E1]

    if hasattr(fact_ledger, "Ledger"):
        assert result == fact_ledger.Ledger(
            runs=[R1], observations=[O1, O2], events=[E1, E1]
        )

    runs_text = (led / "runs.jsonl").read_bytes().decode("utf-8")
    assert runs_text == json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n"


def test_read_raises_ledger_error_naming_file_and_line(tmp_path):
    led = tmp_path / "led"
    led.mkdir()
    valid = json.dumps(O1, ensure_ascii=False, sort_keys=True)
    (led / "observations.jsonl").write_bytes(
        (valid + "\n" + "\n" + "oops" + "\n").encode("utf-8")
    )

    with pytest.raises(fact_ledger.LedgerError) as excinfo:
        fact_ledger.read(str(led))
    message = str(excinfo.value)
    assert "observations.jsonl" in message
    assert "3" in message


def test_read_missing_directory_returns_empty_ledger(tmp_path):
    missing = tmp_path / "does-not-exist"
    assert not missing.exists()

    result = fact_ledger.read(str(missing))
    assert field(result, "runs") == []
    assert field(result, "observations") == []
    assert field(result, "events") == []

    if hasattr(fact_ledger, "Ledger"):
        assert result == fact_ledger.Ledger(runs=[], observations=[], events=[])