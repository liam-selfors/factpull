# hotdocs-criterion: sha256:d7c63794af314a51e78cfd292f3aa23f5b584c82b6e979ec4241c13e3f0e55fd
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


def schema_of(call_record):
    args, kwargs = call_record
    return args[2] if len(args) > 2 else kwargs.get("schema")


def check_calls(calls):
    return [c for c in calls if "checks" in (schema_of(c) or {}).get("properties", {})]


PARTICIPANTS = [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]
ENTITIES = [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]
TABLES = [
    {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
     "rows": [["case material", "rubber"]]},
]


def run(d, stub, tables):
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[make_fact(), None]]}
    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        participants=PARTICIPANTS,
        entities=ENTITIES,
    )
    if tables is not None:
        kwargs["tables"] = tables
    return ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)


def test_ac_lpipe_006_cross_source_with_tables(tmp_path):
    d = tmp_path / "one"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, TABLES)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = check_calls(calls)
    assert len(checks) == 1
    args, kwargs = checks[0]
    texts = [str(a) for a in args[:2]] + [str(v) for v in kwargs.values() if isinstance(v, str)]
    assert any('(said: "plastic")' in t for t in texts)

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


def test_ac_lpipe_006_without_tables(tmp_path):
    d = tmp_path / "two"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, None)

    assert field(result, "parties") == 2
    assert field(result, "open") == 0
    assert check_calls(calls) == []

    batches = field(result, "batches")
    party_batches = [b for b in batches if field(b, "entity") == "party"]
    assert len(party_batches) == 1
    columns = list(field(party_batches[0], "columns"))
    names = sorted(r[columns.index("name")] for r in field(party_batches[0], "rows"))
    assert names == ["Ann Lee", "Jeff Ader"]