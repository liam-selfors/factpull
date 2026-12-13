# hotdocs-criterion: sha256:9440b34a4dd3c351f3b8928cb92653b9ef64eb8250d4e6de4bb54ed8634ed08b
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
    def stub(*args, **kwargs):
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        props = (schema or {}).get("properties", {}) if isinstance(schema, dict) else {}
        texts = [a for a in args if isinstance(a, str)]
        for key in ("prompt", "system", "user", "lines", "text"):
            if isinstance(kwargs.get(key), str):
                texts.append(kwargs[key])
        record = {
            "schema_keys": sorted(props.keys()),
            "texts": texts,
            "model": kwargs.get("model"),
            "cache_dir": None if kwargs.get("cache_dir") is None else str(kwargs.get("cache_dir")),
        }
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "pairs" in props:
            return {"pairs": []}
        if "groups" in props:
            return {"groups": []}
        return {}

    return stub


def read_log(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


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


def test_ac_lpipe_006_cross_source_and_parties(tmp_path):
    d = tmp_path / "with_tables"
    d.mkdir()
    log1 = tmp_path / "calls1.jsonl"
    extraction, participants, entities, tables = inputs()
    result = ledger_pipeline.record_and_detect(
        [extraction], {"a": "ha"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(str(log1)), cache_dir=str(d / "llm"),
        participants=participants, entities=entities, tables=tables,
    )

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    calls = read_log(log1)
    checks = [c for c in calls if "checks" in c["schema_keys"]]
    assert len(checks) == 1
    assert any('(said: "plastic")' in t for t in checks[0]["texts"])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    columns = list(field(disc[0], "columns"))
    rows = field(disc[0], "rows")
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    # Same call in a fresh directory, without tables.
    d2 = tmp_path / "without_tables"
    d2.mkdir()
    log2 = tmp_path / "calls2.jsonl"
    extraction, participants, entities, _ = inputs()
    result2 = ledger_pipeline.record_and_detect(
        [extraction], {"a": "ha"},
        ledger_dir=str(d2 / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(str(log2)), cache_dir=str(d2 / "llm"),
        participants=participants, entities=entities,
    )
    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    calls2 = read_log(log2)
    assert not any("checks" in c["schema_keys"] for c in calls2)