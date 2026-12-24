# hotdocs-criterion: sha256:b364ef72c3522a10e34bbcf4e241dcf3df4fed19b4bfcfe2504eae41cdef3fc1
import json
from pathlib import Path

import ledger_pipeline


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


def is_align_call(schema):
    return isinstance(schema, dict) and "groups" in (schema.get("required") or [])


def test_ac_lpipe_004(tmp_path):
    d = tmp_path / "first"
    d.mkdir()
    calls = []

    def stub(prompt, lines, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"prompt": prompt, "lines": lines, "schema": schema,
                      "model": model, "cache_dir": cache_dir, "kwargs": kwargs})
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

    result = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(d / "llm"))

    # The stub's alignment call happened exactly once, with model "m" and cache_dir d/"llm".
    align_calls = [c for c in calls if is_align_call(c["schema"])]
    assert len(align_calls) == 1
    assert align_calls[0]["model"] == "m"
    assert str(align_calls[0]["cache_dir"]) == str(d / "llm")
    for c in calls:
        assert c["model"] == "m"
        assert str(c["cache_dir"]) == str(d / "llm")

    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"value_conflict": 1}

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    obs_path = d / "led" / "observations.jsonl"
    lines = [ln for ln in obs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 2
    second = json.loads(lines[1])
    assert second["claim_key"] == "attribute|decision|original value|value"

    # Same call without match_model and call, in a fresh directory.
    d2 = tmp_path / "second"
    d2.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d2 / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        cache_dir=str(d2 / "llm"))
    assert field(result2, "open") == 0