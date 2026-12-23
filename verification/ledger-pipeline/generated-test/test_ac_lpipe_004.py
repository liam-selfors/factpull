# hotdocs-criterion: sha256:efcf2ac557b9942c3445091514a93eb4e741aaa23772e1dfc0f6990b8ce58434
"""AC-LPIPE-004: record_and_detect passes match_model, call and cache_dir to the
claim matcher, records observations with their raw claim keys, and reports the
value conflict found once the two attribute claims are matched."""

import json
import os

import ledger_pipeline


NOW = "2026-12-10T10:00:00Z"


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


def call_model(call):
    if "model" in call["kwargs"]:
        return call["kwargs"]["model"]
    return call["args"][3] if len(call["args"]) > 3 else None


def call_cache_dir(call):
    if "cache_dir" in call["kwargs"]:
        return call["kwargs"]["cache_dir"]
    return call["args"][4] if len(call["args"]) > 4 else None


def call_schema(call):
    if len(call["args"]) > 2:
        return call["args"][2]
    return call["kwargs"].get("schema")


def is_align_call(call):
    schema = call_schema(call)
    return isinstance(schema, dict) and "groups" in (schema.get("required") or [])


def test_ac_lpipe_004(tmp_path, monkeypatch):
    # Run from an empty working directory so dependencies come from the tool root.
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    d = tmp_path / "d"
    d.mkdir()
    assert list(d.iterdir()) == []

    calls = []
    stub = make_stub(calls)
    result = ledger_pipeline.record_and_detect(
        make_extractions(),
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"),
        model_name="m",
        now=NOW,
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
    )

    # The stub was called once (the claim-alignment call) with model "m"
    # and cache_dir d/"llm"; every call it got carried those arguments.
    assert calls, "the stub was never called"
    align_calls = [c for c in calls if is_align_call(c)]
    assert len(align_calls) == 1
    for c in calls:
        assert call_model(c) == "m"
        assert os.fspath(call_cache_dir(c)) == str(d / "llm")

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
    lines = [ln for ln in obs_path.read_text(encoding="utf-8").split("\n") if ln.strip()]
    assert len(lines) >= 2
    second = json.loads(lines[1])
    assert second["claim_key"] == "attribute|decision|original value|value"

    # Same call without match_model and call, in a fresh directory.
    d2 = tmp_path / "d2"
    d2.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        make_extractions(),
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d2 / "led"),
        model_name="m",
        now=NOW,
        cache_dir=str(d2 / "llm"),
    )
    assert field(result2, "open") == 0