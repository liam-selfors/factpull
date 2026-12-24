# hotdocs-criterion: sha256:a7a0f50e525ee14f8937be9905d0ee5168c734c06e8a07f1c78b072aa303b812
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

PARTICIPANTS = [
    {"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}
]
ENTITIES = [
    {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
]
TABLES = [
    {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
     "rows": [["case material", "rubber"]]},
]


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        props = (schema or {}).get("properties", {})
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


def schema_props(call_record):
    args, kwargs = call_record
    schema = args[2] if len(args) > 2 else kwargs.get("schema")
    return (schema or {}).get("properties", {})


def call_text(call_record):
    args, kwargs = call_record
    parts = [a for a in args if isinstance(a, str)]
    parts += [v for v in kwargs.values() if isinstance(v, str)]
    return "\n".join(parts)


def run(d, stub, tables):
    d.mkdir(parents=True, exist_ok=True)
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[dict(FACT), None]]}
    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        participants=[dict(p) for p in PARTICIPANTS],
        entities=[dict(e) for e in ENTITIES],
    )
    if tables is not None:
        kwargs["tables"] = tables
    return ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)


def test_ac_lpipe_006(tmp_path):
    stub, calls = make_stub()
    tables = [
        {"source_id": t["source_id"], "entity": t["entity"], "columns": list(t["columns"]),
         "rows": [list(r) for r in t["rows"]]}
        for t in TABLES
    ]
    result = run(tmp_path / "d1", stub, tables)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks_calls = [c for c in calls if "checks" in schema_props(c)]
    assert len(checks_calls) == 1
    assert '(said: "plastic")' in call_text(checks_calls[0])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    # Same call in a fresh directory without tables
    stub2, calls2 = make_stub()
    result2 = run(tmp_path / "d2", stub2, None)
    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    assert not [c for c in calls2 if "checks" in schema_props(c)]