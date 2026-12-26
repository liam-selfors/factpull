# hotdocs-criterion: sha256:9f0e87606010c310406e1fb6332035a7d849b671b702879e5320530be1b14de9
import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CLAIM_KEY = "attribute|decision|case material|value"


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

    def stub(prompt, lines, schema, *args, **kwargs):
        calls.append({"prompt": prompt, "lines": lines, "schema": schema, "args": args, "kwargs": kwargs})
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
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


def is_checks(call):
    schema = call["schema"]
    return isinstance(schema, dict) and "checks" in schema.get("properties", {})


def batch_by_entity(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def run(d, stub, with_tables):
    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        participants=make_participants(),
        entities=make_entities(),
    )
    if with_tables:
        kwargs["tables"] = make_tables()
    return ledger_pipeline.record_and_detect([make_extraction()], {"a": "ha"}, **kwargs)


def test_ac_lpipe_006_cross_source_and_parties(tmp_path):
    d = tmp_path / "first"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, with_tables=True)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    check_calls = [c for c in calls if is_checks(c)]
    assert len(check_calls) == 1
    c = check_calls[0]
    text = str(c["prompt"]) + "\n" + str(c["lines"])
    assert '(said: "plastic")' in text

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batch = batch_by_entity(field(result, "batches"), "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == CLAIM_KEY


def test_ac_lpipe_006_without_tables(tmp_path):
    d = tmp_path / "second"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, with_tables=False)

    assert field(result, "parties") == 2
    assert field(result, "open") == 0
    assert not any(is_checks(c) for c in calls)

    party_batch = batch_by_entity(field(result, "batches"), "party")
    columns = list(field(party_batch, "columns"))
    names = sorted(r[columns.index("name")] for r in field(party_batch, "rows"))
    assert names == ["Ann Lee", "Jeff Ader"]