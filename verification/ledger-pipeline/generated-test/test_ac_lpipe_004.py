# hotdocs-criterion: sha256:cf2fa7805e7bf9592045fbfd9ef0ab788e13cc51f1736f4795525d70c10fca50
"""AC-LPIPE-004: record_and_detect passes match_model/call/cache_dir through to
claim matching, so two differently named attribute claims become one claim
with a value conflict; without a match model they stay apart."""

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
        prompt = args[0] if len(args) > 0 else kwargs.get("prompt")
        lines = args[1] if len(args) > 1 else kwargs.get("lines")
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        model = kwargs["model"] if "model" in kwargs else (args[3] if len(args) > 3 else None)
        cache_dir = kwargs["cache_dir"] if "cache_dir" in kwargs else (args[4] if len(args) > 4 else None)
        calls.append({
            "prompt": prompt,
            "lines": lines,
            "schema": schema,
            "model": model,
            "cache_dir": cache_dir,
        })
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

    return stub


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def is_align_schema(schema):
    return (
        isinstance(schema, dict)
        and isinstance(schema.get("properties"), dict)
        and "groups" in schema["properties"]
    )


def test_ac_lpipe_004_match_model_and_call_reach_claim_matching(tmp_path):
    d = tmp_path / "work"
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

    # The stub was used, always with model "m" and cache_dir d/"llm";
    # the claim-alignment call was made exactly once.
    assert len(calls) >= 1
    for c in calls:
        assert c["model"] == "m"
        assert str(c["cache_dir"]) == str(d / "llm")
    align_calls = [c for c in calls if is_align_schema(c["schema"])]
    assert len(align_calls) == 1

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

    observations = read_jsonl(d / "led" / "observations.jsonl")
    assert len(observations) >= 2
    assert observations[1]["claim_key"] == "attribute|decision|original value|value"


def test_ac_lpipe_004_without_match_model_no_conflict(tmp_path):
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