# hotdocs-criterion: sha256:881126d5f020ba84b3cbbcf42a517f13780ab5cae17b3c096ce8f49a51f413af
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case material",
        "attribute": "value",
        "value": "plastic",
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "a",
            "location": {"start": 0, "end": 7},
            "quote": "plastic",
            "confidence": 0.9,
        },
    }


def make_stub(log_path):
    log_path = Path(log_path)

    def stub(prompt, lines, schema, *args, **kwargs):
        props = sorted((schema or {}).get("properties", {}).keys())
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"props": props, "prompt": prompt, "lines": lines}) + "\n")
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "pairs" in props:
            return {"pairs": []}
        if "groups" in props:
            return {"groups": []}
        if "judgments" in props:
            return {"judgments": []}
        return {}

    return stub


def read_log(log_path):
    log_path = Path(log_path)
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def inputs():
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[make_fact(), None]]}
    participants = [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]
    entities = [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]
    tables = [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
        {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
         "rows": [["case material", "rubber"]]},
    ]
    return extraction, participants, entities, tables


def test_ac_lpipe_006(tmp_path):
    d = tmp_path / "one"
    d.mkdir()
    log1 = tmp_path / "log1.jsonl"
    extraction, participants, entities, tables = inputs()
    result = ledger_pipeline.record_and_detect(
        [extraction], {"a": "ha"}, ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(log1), cache_dir=str(d / "llm"), participants=participants,
        entities=entities, tables=tables)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    calls = read_log(log1)
    checks = [c for c in calls if "checks" in c["props"]]
    assert len(checks) == 1
    assert '(said: "plastic")' in str(checks[0]["lines"])

    model = field(result, "model")
    names = [field(e, "name") for e in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    columns = list(field(disc[0], "columns"))
    rows = list(field(disc[0], "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    # Fresh directory, no tables.
    d2 = tmp_path / "two"
    d2.mkdir()
    log2 = tmp_path / "log2.jsonl"
    extraction, participants, entities, _ = inputs()
    result2 = ledger_pipeline.record_and_detect(
        [extraction], {"a": "ha"}, ledger_dir=str(d2 / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(log2), cache_dir=str(d2 / "llm"), participants=participants,
        entities=entities)

    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    calls2 = read_log(log2)
    assert not [c for c in calls2 if "checks" in c["props"]]