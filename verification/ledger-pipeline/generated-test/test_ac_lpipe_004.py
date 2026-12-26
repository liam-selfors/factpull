# hotdocs-criterion: sha256:e9d06222f7da6a41a7124791cbb62004774cb3d06c5ec34744c02f150375751c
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


def _required(schema):
    try:
        return list(schema.get("required", []))
    except AttributeError:
        return []


def test_ac_lpipe_004_matched_claims_give_one_value_conflict(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    calls = []

    def stub(prompt, lines, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"prompt": prompt, "lines": lines, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}

    result = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(d / "llm"))

    # The stub was called (the alignment call exactly once) with model "m" and cache_dir d/"llm".
    assert len(calls) >= 1
    align_calls = [c for c in calls if _required(c["schema"]) == ["groups"]
                   and "properties" in c["schema"]
                   and "members" in json.dumps(c["schema"])
                   and "line" in str(c["prompt"]).lower()
                   and "property" in str(c["prompt"]).lower()]
    assert len(align_calls) == 1
    for c in calls:
        assert c["model"] == "m"
        assert c["cache_dir"] is not None
        assert str(Path(c["cache_dir"])) == str(d / "llm")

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
    records = [json.loads(line) for line in obs_path.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    assert len(records) >= 2
    assert records[1]["claim_key"] == "attribute|decision|original value|value"


def test_ac_lpipe_004_without_match_model_nothing_open(tmp_path):
    d = tmp_path / "fresh"
    d.mkdir()
    result = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        cache_dir=str(d / "llm"))
    assert field(result, "open") == 0