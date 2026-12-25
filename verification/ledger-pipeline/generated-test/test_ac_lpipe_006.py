# hotdocs-criterion: sha256:c61061c94b570259acc191455027e5670f295089e68262db9e09ff970699219d
import copy

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FACT = {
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

PARTICIPANTS = [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]
ENTITIES = [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]
TABLES = [
    {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
     "rows": [["case material", "rubber"]]},
]


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        schema = kwargs.get("schema")
        if schema is None and len(args) >= 3:
            schema = args[2]
        props = (schema or {}).get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "judgments" in props:
            return {"judgments": []}
        return {}

    return stub, calls


def schema_of(call_record):
    args, kwargs = call_record
    schema = kwargs.get("schema")
    if schema is None and len(args) >= 3:
        schema = args[2]
    return schema


def is_checks_call(call_record):
    schema = schema_of(call_record)
    return isinstance(schema, dict) and "checks" in schema.get("properties", {})


def text_of(call_record):
    args, kwargs = call_record
    parts = [a for a in args if isinstance(a, str)]
    parts += [v for v in kwargs.values() if isinstance(v, str)]
    return "\n".join(parts)


def run(d, stub, tables):
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[copy.deepcopy(FACT), None]]}
    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        participants=copy.deepcopy(PARTICIPANTS),
        entities=copy.deepcopy(ENTITIES),
    )
    if tables is not None:
        kwargs["tables"] = copy.deepcopy(tables)
    return ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)


def test_ac_lpipe_006_cross_source_with_tables(tmp_path):
    d = tmp_path / "first"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, TABLES)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = [c for c in calls if is_checks_call(c)]
    assert len(checks) == 1
    assert '(said: "plastic")' in text_of(checks[0])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = [b for b in field(result, "batches") if field(b, "entity") == "discrepancy"]
    assert len(batches) == 1
    batch = batches[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"


def test_ac_lpipe_006_without_tables(tmp_path):
    d = tmp_path / "second"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, None)

    assert field(result, "parties") == 2
    assert field(result, "open") == 0
    assert not [c for c in calls if is_checks_call(c)]

    model = field(result, "model")
    party_batches = [b for b in field(result, "batches") if field(b, "entity") == "party"]
    assert len(party_batches) == 1
    pcols = list(field(party_batches[0], "columns"))
    party_names = sorted(r[pcols.index("name")] for r in field(party_batches[0], "rows"))
    assert party_names == ["Ann Lee", "Jeff Ader"]
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]