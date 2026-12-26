# hotdocs-criterion: sha256:53668b6cb0f0e3dde744a47ca3c664e623183068578d61dc331bf240726a17ae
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


def make_stub(log_path):
    def stub(prompt, lines, schema, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "prompt": prompt,
                "lines": lines,
                "model": model,
                "cache_dir": None if cache_dir is None else str(cache_dir),
            }) + "\n")
        return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
    return stub


def read_log(log_path):
    if not Path(log_path).exists():
        return []
    return [json.loads(line) for line in Path(log_path).read_text(encoding="utf-8").splitlines() if line.strip()]


def find_batch(batches, entity):
    for b in batches:
        if field(b, "entity") == entity:
            return b
    raise AssertionError("no batch for " + entity)


def test_ac_lpipe_004(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    log_path = tmp_path / "stub_calls.jsonl"
    stub = make_stub(str(log_path))

    result = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(d / "llm"),
    )

    calls = read_log(log_path)
    assert len(calls) >= 1
    align_prompt = "Each numbered line is a claimed value of a property of some thing"
    align_calls = [c for c in calls if c["prompt"].startswith(align_prompt)]
    assert len(align_calls) == 1
    for c in calls:
        assert c["model"] == "m"
        assert c["cache_dir"] == str(d / "llm")

    assert field(result, "open") == 1
    open_by_kind = field(result, "open_by_kind")
    assert dict(open_by_kind) == {"value_conflict": 1}

    batch = find_batch(field(result, "batches"), "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    obs_lines = [
        json.loads(line)
        for line in (d / "led" / "observations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(obs_lines) >= 2
    assert obs_lines[1]["claim_key"] == "attribute|decision|original value|value"

    fresh = tmp_path / "fresh"
    fresh.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(fresh / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        cache_dir=str(fresh / "llm"),
    )
    assert field(result2, "open") == 0