# hotdocs-criterion: sha256:bacbd23d7fcd678ec4d6702fafc65be0193a81b7353755122427277e7ec36025
import json
from pathlib import Path

import ledger_pipeline


ALIGN_START = "Each numbered line is a claimed value of a property of some thing"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(entity_type, entity_name, attribute, value, source_id, quote):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 5},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def make_extractions():
    t5 = make_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "a", "$5 MM")
    t4 = make_fact("decision", "Original value", "value", "$4 MM", "b", "$4 MM")
    return [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[t5, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[t4, None]]},
    ]


def find_batch(batches, entity):
    for batch in batches:
        if field(batch, "entity") == entity:
            return batch
    raise AssertionError("no batch for " + entity)


def test_ac_lpipe_004_matched_claims_keep_first_key(tmp_path):
    d = tmp_path
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

    result = ledger_pipeline.record_and_detect(
        make_extractions(),
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-10T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
    )

    # The stub was called (the claim-matching call exactly once), with model "m"
    # and cache_dir d/"llm".
    assert len(calls) >= 1
    for args, kwargs in calls:
        assert kwargs.get("model") == "m"
        assert str(kwargs.get("cache_dir")) == str(d / "llm")
    align_calls = [c for c in calls if c[0] and isinstance(c[0][0], str) and c[0][0].startswith(ALIGN_START)]
    assert len(align_calls) == 1

    assert field(result, "open") == 1
    assert field(result, "open_by_kind") == {"value_conflict": 1}

    batch = find_batch(field(result, "batches"), "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    lines = [
        line
        for line in (d / "led" / "observations.jsonl").read_text(encoding="utf-8").split("\n")
        if line.strip()
    ]
    assert len(lines) >= 2
    second = json.loads(lines[1])
    assert second["claim_key"] == "attribute|decision|original value|value"


def test_ac_lpipe_004_without_matching_no_conflict(tmp_path):
    d = tmp_path / "fresh"
    d.mkdir()

    result = ledger_pipeline.record_and_detect(
        make_extractions(),
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-10T10:00:00Z",
        cache_dir=str(d / "llm"),
    )

    assert field(result, "open") == 0