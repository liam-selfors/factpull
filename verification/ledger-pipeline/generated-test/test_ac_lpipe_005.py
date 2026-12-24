# hotdocs-criterion: sha256:00a5ab81288c722445ee99fa24a43edc81aa2fee0cbe7c69798bd3dfab3314c7
import os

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


def _schema_of(args, kwargs):
    if "schema" in kwargs:
        return kwargs["schema"]
    if len(args) >= 3:
        return args[2]
    for a in args:
        if isinstance(a, dict) and "properties" in a:
            return a
    return None


def test_ac_lpipe_005(tmp_path):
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
        schema = _schema_of(args, kwargs)
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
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

    # The stub was called exactly once, with a "pairs" schema, model "m", cache_dir d/"llm".
    assert len(calls) == 1, calls
    args, kwargs = calls[0]
    schema = _schema_of(args, kwargs)
    assert isinstance(schema, dict)
    assert "pairs" in schema.get("properties", {})
    assert kwargs.get("model") == "m"
    assert kwargs.get("cache_dir") is not None
    assert os.fspath(kwargs["cache_dir"]) == cache_dir

    # Result counts.
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # The discrepancy batch has one contradiction row.
    batches = list(field(result, "batches"))
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1, [field(b, "entity") for b in batches]
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1, rows
    row = rows[0]
    assert row[columns.index("kind")] == "contradiction"
    assert row[columns.index("claim_key")] == "entity|action_item|reallocate to llodra"