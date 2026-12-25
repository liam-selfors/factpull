# hotdocs-criterion: sha256:105cb0ddedfbd0bc1cd7f775eb419b690392b95426b4c4cd9ceb8d080b48a2dc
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


def make_stub(calls):
    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
    return stub


def call_model(c):
    if "model" in c["kwargs"]:
        return c["kwargs"]["model"]
    return c["args"][3] if len(c["args"]) > 3 else None


def call_cache_dir(c):
    if "cache_dir" in c["kwargs"]:
        return c["kwargs"]["cache_dir"]
    return c["args"][4] if len(c["args"]) > 4 else None


def is_align_call(c):
    prompt = c["args"][0] if c["args"] else c["kwargs"].get("prompt", "")
    schema = c["args"][2] if len(c["args"]) > 2 else c["kwargs"].get("schema")
    return (
        isinstance(prompt, str)
        and prompt.startswith("Each numbered line is a claimed value of a property of some thing")
        and isinstance(schema, dict)
        and schema.get("required") == ["groups"]
    )


def test_ac_lpipe_004(tmp_path):
    d = tmp_path / "one"
    d.mkdir()
    calls = []
    stub = make_stub(calls)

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

    # The stub was called (the matching call exactly once) with model "m" and cache_dir d/"llm".
    assert len(calls) >= 1
    align_calls = [c for c in calls if is_align_call(c)]
    assert len(align_calls) == 1
    for c in calls:
        assert call_model(c) == "m"
        assert str(call_cache_dir(c)) == str(d / "llm")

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

    # Same way without match_model and call, in a fresh directory.
    d2 = tmp_path / "two"
    d2.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        make_extractions(),
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d2 / "led"),
        model_name="m",
        now="2026-12-10T10:00:00Z",
        cache_dir=str(d2 / "llm"),
    )
    assert field(result2, "open") == 0