# hotdocs-criterion: sha256:d9e997dd85bfce0f1ab6509611d1f169b43450f2a3d1bbce2c6da26829cfdb26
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


def test_ac_lpipe_005_contradiction_pair_from_single_call(tmp_path):
    d = tmp_path
    fa = make_fact("action_item", "Reallocate to Llodra", "a", "to me")
    fb = make_fact("decision", "Allocate to Ader", "b", "Ader")
    extractions = [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        if len(args) >= 3:
            schema = args[2]
        else:
            schema = kwargs.get("schema")
        props = (schema or {}).get("properties", {})
        if "pairs" in props:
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

    # The stub was called exactly once, with a "pairs" schema, model "m" and cache_dir d/"llm".
    assert len(calls) == 1
    args, kwargs = calls[0]
    schema = args[2] if len(args) >= 3 else kwargs.get("schema")
    assert "pairs" in schema["properties"]
    assert kwargs.get("model") == "m"
    assert str(kwargs.get("cache_dir")) == str(d / "llm")

    # The result has open 1 and open_by_kind {"contradiction": 1}.
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # The discrepancy batch's one row has kind "contradiction" and the expected claim_key.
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