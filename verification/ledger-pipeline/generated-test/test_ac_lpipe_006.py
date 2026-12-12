# hotdocs-criterion: sha256:a0c1fd86caa1a2626952a6a1d2bcadde73f4d546e909799d1f9c8fe9c8dd86b4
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


def make_extraction():
    return {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[make_fact(), None]]}


def make_participants():
    return [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]


def make_entities():
    return [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]


def make_tables():
    return [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
        {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
         "rows": [["case material", "rubber"]]},
    ]


def make_stub():
    calls = []

    def _schema_of(args, kwargs):
        if "schema" in kwargs:
            return kwargs["schema"]
        if len(args) > 2:
            return args[2]
        return None

    def stub(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        schema = _schema_of(args, kwargs)
        props = (schema or {}).get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        return {}

    def checks_calls():
        n = 0
        for args, kwargs in calls:
            schema = _schema_of(args, kwargs)
            if isinstance(schema, dict) and "checks" in schema.get("properties", {}):
                n += 1
        return n

    return stub, calls, checks_calls


def test_ac_lpipe_006_with_tables(tmp_path):
    d = tmp_path / "with_tables"
    d.mkdir()
    stub, calls, checks_calls = make_stub()

    result = ledger_pipeline.record_and_detect(
        [make_extraction()], {"a": "ha"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(d / "llm"),
        participants=make_participants(), entities=make_entities(), tables=make_tables(),
    )

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    assert checks_calls() == 1

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = field(batch, "rows")
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"


def test_ac_lpipe_006_without_tables(tmp_path):
    d = tmp_path / "without_tables"
    d.mkdir()
    stub, calls, checks_calls = make_stub()

    result = ledger_pipeline.record_and_detect(
        [make_extraction()], {"a": "ha"},
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=stub, cache_dir=str(d / "llm"),
        participants=make_participants(), entities=make_entities(),
    )

    assert field(result, "parties") == 2
    assert field(result, "open") == 0
    assert checks_calls() == 0

    batches = field(result, "batches")
    party_batches = [b for b in batches if field(b, "entity") == "party"]
    assert len(party_batches) == 1
    pb = party_batches[0]
    cols = list(field(pb, "columns"))
    party_names = sorted(r[cols.index("name")] for r in field(pb, "rows"))
    assert party_names == ["Ann Lee", "Jeff Ader"]