# hotdocs-criterion: sha256:85ef17a036b269510f5288e16fd76152b2193ebf568ed28d668703f2bba8971d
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


def test_ac_lpipe_004(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    log_path = tmp_path / "stub_calls.log"
    stub = make_stub(log_path)
    led = d / "led"
    llm = d / "llm"

    result = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(led), model_name="m", now="2026-12-10T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(llm),
    )

    # The stub was called once with model "m" and cache_dir d/"llm"
    assert log_path.exists()
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert calls[0]["model"] == "m"
    assert calls[0]["cache_dir"] == str(llm)

    # open 1, open_by_kind {"value_conflict": 1}
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"value_conflict": 1}

    # The discrepancy batch's one row
    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = field(batch, "rows")
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("claim_key")] == "attribute|risk|cmp deal misallocated|amount"
    assert row[columns.index("observed_values")] == "$4 mm / $5 mm"

    # observations.jsonl's second observation keeps its recorded claim key
    obs_lines = [
        json.loads(line)
        for line in (led / "observations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(obs_lines) >= 2
    assert obs_lines[1]["claim_key"] == "attribute|decision|original value|value"

    # Same call without match_model and call, in a fresh directory
    d2 = tmp_path / "fresh"
    d2.mkdir()
    result2 = ledger_pipeline.record_and_detect(
        make_extractions(), {"a": "ha", "b": "hb"},
        ledger_dir=str(d2 / "led"), model_name="m", now="2026-12-10T10:00:00Z",
        cache_dir=str(d2 / "llm"),
    )
    assert field(result2, "open") == 0