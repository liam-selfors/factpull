# hotdocs-criterion: sha256:6e6cd5e5ae9646c74cf1b57ea1234e421e12cafb80c5da04c9833dd285ff9f52
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(entity_type, entity_name, source_id, quote):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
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


def test_ac_lpipe_005_contradiction_via_stub_call(tmp_path):
    d = tmp_path
    fa = make_fact("action_item", "Reallocate to Llodra", "a", "to me")
    fb = make_fact("decision", "Allocate to Ader", "b", "Ader")
    extractions = [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
    ]

    calls = []

    def stub(*args, **kwargs):
        prompt = args[0] if len(args) > 0 else kwargs.get("prompt")
        lines = args[1] if len(args) > 1 else kwargs.get("lines")
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        calls.append({
            "prompt": prompt,
            "lines": lines,
            "schema": schema,
            "model": kwargs.get("model"),
            "cache_dir": kwargs.get("cache_dir"),
        })
        props = (schema or {}).get("properties", {})
        if "pairs" in props:
            return {"pairs": [{"a": 1, "b": 2, "confidence": 0.9}]}
        return {"groups": []}

    result = ledger_pipeline.record_and_detect(
        extractions,
        {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
    )

    # The stub was called exactly once, with the contradiction schema.
    assert len(calls) == 1, calls
    only = calls[0]
    assert isinstance(only["schema"], dict)
    assert "pairs" in only["schema"].get("properties", {})
    assert only["model"] == "m"
    assert only["cache_dir"] is not None
    assert Path(only["cache_dir"]) == d / "llm"

    # Counts.
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # The discrepancy batch's one row.
    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1, [field(b, "entity") for b in batches]
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = field(batch, "rows")
    assert len(rows) == 1, rows
    row = rows[0]
    assert row[columns.index("kind")] == "contradiction"
    assert row[columns.index("claim_key")] == "entity|action_item|reallocate to llodra"