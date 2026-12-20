# hotdocs-criterion: sha256:df7ba8a477a1dadfb50fdea5f6741f23b2376406e28059069cc22af8f787402c
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact(entity_type, entity_name, attribute, value, source_id):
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
            "quote": value,
            "confidence": 0.9,
        },
    }


def _extractions():
    t5 = _fact("risk", "CMP deal misallocated", "amount", "$5 MM", "a")
    t4 = _fact("decision", "Original value", "value", "$4 MM", "b")
    return [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[t5, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[t4, None]]},
    ]


CURRENT = {"a": "ha", "b": "hb"}
NOW = "2026-12-10T10:00:00Z"


def _is_align_schema(schema):
    try:
        return "groups" in schema.get("required", [])
    except AttributeError:
        return False


def test_ac_lpipe_004(tmp_path):
    d = tmp_path
    calls = []

    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": dict(kwargs)})
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

    led = str(d / "led")
    cache = str(d / "llm")
    result = ledger_pipeline.record_and_detect(
        _extractions(), dict(CURRENT), ledger_dir=led, model_name="m", now=NOW,
        match_model="m", call=stub, cache_dir=cache,
    )

    # The stub was called (the alignment call exactly once), always with model "m" and cache_dir d/"llm".
    assert len(calls) >= 1
    for c in calls:
        assert c["kwargs"].get("model") == "m"
        assert c["kwargs"].get("cache_dir") == cache
    align_calls = [c for c in calls if len(c["args"]) >= 3 and _is_align_schema(c["args"][2])]
    assert len(align_calls) == 1

    assert field(result, "open") == 1
    assert field(result, "open_by_kind") == {"value_conflict": 1}

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = field(batch, "rows")
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    lines = [ln for ln in (d / "led" / "observations.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 2
    second = json.loads(lines[1])
    assert second["claim_key"] == "attribute|decision|original value|value"

    # Same call without match_model and call, in a fresh directory.
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        _extractions(), dict(CURRENT), ledger_dir=str(fresh / "led"), model_name="m", now=NOW,
        cache_dir=str(fresh / "llm"),
    )
    assert field(result2, "open") == 0