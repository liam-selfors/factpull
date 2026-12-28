# hotdocs-criterion: sha256:559df6a7d5b10424e1caaef313ff417dc2cdd28a43627a65d6aadf3fb0bc23d9
import json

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


def test_ac_lpipe_005_contradiction_from_stub_call(tmp_path):
    d = tmp_path
    log_path = d / "calls.log"

    fa = make_fact("action_item", "Reallocate to Llodra", "a", "to me")
    fb = make_fact("decision", "Allocate to Ader", "b", "Ader")
    extractions = [
        {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]},
        {"source_id": "b", "pass_no": 1, "prompt_version": "p", "facts": [[fb, None]]},
    ]

    def stub(prompt, text, schema, *args, model=None, cache_dir=None, **kwargs):
        props = sorted((schema or {}).get("properties", {}).keys())
        record = {
            "properties": props,
            "model": model,
            "cache_dir": None if cache_dir is None else str(cache_dir),
        }
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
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

    # The stub was called exactly once, with a "pairs" schema, model "m", cache_dir d/"llm".
    assert log_path.exists()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert "pairs" in rec["properties"]
    assert rec["model"] == "m"
    assert rec["cache_dir"] == str(d / "llm")

    # open 1, open_by_kind {"contradiction": 1}
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"contradiction": 1}

    # The discrepancy batch's one row.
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