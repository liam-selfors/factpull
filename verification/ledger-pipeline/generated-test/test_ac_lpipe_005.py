# hotdocs-criterion: sha256:5d210010f500d9728d39e12f33cb04bbc2c5deb9e967d4309863a2483d039db8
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


def _schema_of(args, kwargs):
    if len(args) > 2:
        return args[2]
    return kwargs.get("schema")


def _arg(args, kwargs, name, index):
    if name in kwargs:
        return kwargs[name]
    if len(args) > index:
        return args[index]
    return None


def test_ac_lpipe_005_contradiction_from_stub_pairs(tmp_path):
    d = tmp_path
    fa = _fact("action_item", "Reallocate to Llodra", "a", "to me")
    fb = _fact("decision", "Allocate to Ader", "b", "Ader")
    extractions = [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        schema = _schema_of(args, kwargs) or {}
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

    # The stub was called exactly once, with the contradiction schema.
    assert len(calls) == 1, calls
    args, kwargs = calls[0]
    schema = _schema_of(args, kwargs)
    assert isinstance(schema, dict)
    assert "pairs" in schema.get("properties", {})
    assert _arg(args, kwargs, "model", 3) == "m"
    passed_cache = _arg(args, kwargs, "cache_dir", 4)
    assert passed_cache is not None
    assert os.fspath(passed_cache) == cache_dir

    # Counts.
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # The discrepancy batch.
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