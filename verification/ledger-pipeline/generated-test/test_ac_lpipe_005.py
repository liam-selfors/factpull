# hotdocs-criterion: sha256:da88f114123fefa39f9a2336673c2a53b546f8282123bdf9414b294c34bb5279
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact(entity_type, entity_name, source_id, quote):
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


def _schema_has(schema, key):
    if not isinstance(schema, dict):
        return False
    props = schema.get("properties")
    return isinstance(props, dict) and key in props


def test_ac_lpipe_005_contradiction_detected_with_one_call(tmp_path):
    d = tmp_path
    assert list(d.iterdir()) == []

    fa = _fact("action_item", "Reallocate to Llodra", "a", "to me")
    fb = _fact("decision", "Allocate to Ader", "b", "Ader")
    extractions = [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
    ]

    calls = []

    def stub(*args, **kwargs):
        prompt = args[0] if len(args) > 0 else kwargs.get("prompt")
        lines = args[1] if len(args) > 1 else kwargs.get("lines", kwargs.get("text"))
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        calls.append({
            "prompt": prompt,
            "lines": lines,
            "schema": schema,
            "model": kwargs.get("model"),
            "cache_dir": kwargs.get("cache_dir"),
        })
        if _schema_has(schema, "pairs"):
            return {"pairs": [{"a": 1, "b": 2, "confidence": 0.9}]}
        return {"groups": []}

    ledger_dir = str(d / "led")
    cache_dir = str(d / "llm")

    result = ledger_pipeline.record_and_detect(
        extractions,
        {"a": "ha", "b": "hb"},
        ledger_dir=ledger_dir,
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=cache_dir,
    )

    # Then the stub was called exactly once, with a "pairs" schema, model "m" and cache_dir d/"llm"
    assert len(calls) == 1, calls
    only = calls[0]
    assert _schema_has(only["schema"], "pairs")
    assert only["model"] == "m"
    assert only["cache_dir"] is not None
    assert os.path.normpath(str(only["cache_dir"])) == os.path.normpath(cache_dir)

    # And the result has open 1 and open_by_kind {"contradiction": 1}
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # And the discrepancy batch's one row has kind "contradiction" and the action item's claim_key
    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "contradiction"
    assert row[columns.index("claim_key")] == "entity|action_item|reallocate to llodra"