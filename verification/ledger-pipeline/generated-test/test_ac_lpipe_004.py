# hotdocs-criterion: sha256:cbaa91c27f0efc87a9e56b93ec594f5639e26ac3c16daa9bf3009c8ecd53626f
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


def test_ac_lpipe_004_matching_used_for_detection_ledger_keeps_raw(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    calls = []

    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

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

    # The stub was called once with model "m" and cache_dir d/"llm".
    assert len(calls) == 1
    kwargs = calls[0]["kwargs"]
    args = calls[0]["args"]
    model_arg = kwargs["model"] if "model" in kwargs else args[3]
    cache_arg = kwargs["cache_dir"] if "cache_dir" in kwargs else args[4]
    assert model_arg == "m"
    assert cache_arg is not None
    assert Path(cache_arg) == d / "llm"

    # open 1, open_by_kind {"value_conflict": 1}
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"value_conflict": 1}

    # The discrepancy batch's one row.
    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    rows = field(batch, "rows")
    assert len(rows) == 1
    columns = list(field(batch, "columns"))
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    # The ledger file keeps the observation's raw claim key.
    obs_path = d / "led" / "observations.jsonl"
    lines = [ln for ln in obs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) >= 2
    second = json.loads(lines[1])
    assert second["claim_key"] == "attribute|decision|original value|value"


def test_ac_lpipe_004_without_matching_no_open(tmp_path):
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