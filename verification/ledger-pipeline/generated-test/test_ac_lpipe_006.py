# hotdocs-criterion: sha256:632cc38ebdd372c2c8d1b7ad8981d95a53bcc08b323c4fdeb0ef7d686bb49b81
import os

import ledger_pipeline


CHECK_TEXT = '(said: "plastic")'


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


def make_inputs():
    extraction = {
        "source_id": "a",
        "pass_no": 1,
        "prompt_version": "p",
        "facts": [[make_fact(), None]],
    }
    participants = [
        {"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
    ]
    tables = [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
        {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
         "rows": [["case material", "rubber"]]},
    ]
    return extraction, participants, entities, tables


def make_stub():
    calls = []

    def schema_of(args, kwargs):
        if "schema" in kwargs:
            return kwargs["schema"]
        if len(args) >= 3:
            return args[2]
        return {}

    def stub(*args, **kwargs):
        schema = schema_of(args, kwargs)
        props = (schema or {}).get("properties", {})
        calls.append({"args": args, "kwargs": kwargs, "schema": schema})
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "pairs" in props:
            return {"pairs": []}
        if "groups" in props:
            return {"groups": []}
        if "judgments" in props:
            return {"judgments": []}
        return {}

    return stub, calls


def is_checks(call):
    schema = call["schema"] or {}
    return "checks" in schema.get("properties", {})


def call_text(call):
    args = call["args"]
    kwargs = call["kwargs"]
    parts = []
    for i, name in ((0, "prompt"), (1, "text")):
        if len(args) > i and isinstance(args[i], str):
            parts.append(args[i])
    for k, v in kwargs.items():
        if isinstance(v, str) and k not in ("model", "cache_dir"):
            parts.append(v)
    return "\n".join(parts)


def run(d, with_tables):
    extraction, participants, entities, tables = make_inputs()
    stub, calls = make_stub()
    kwargs = dict(
        ledger_dir=os.path.join(str(d), "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=os.path.join(str(d), "llm"),
        participants=participants,
        entities=entities,
    )
    if with_tables:
        kwargs["tables"] = tables
    result = ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)
    return result, calls


def test_ac_lpipe_006_cross_source_with_tables(tmp_path):
    d = tmp_path / "d1"
    d.mkdir()
    result, calls = run(d, True)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = [c for c in calls if is_checks(c)]
    assert len(checks) == 1
    assert CHECK_TEXT in call_text(checks[0])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batches = field(result, "batches")
    disc = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc) == 1
    batch = disc[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"


def test_ac_lpipe_006_without_tables(tmp_path):
    d = tmp_path / "d2"
    d.mkdir()
    result, calls = run(d, False)

    assert field(result, "parties") == 2
    assert field(result, "open") == 0
    assert not [c for c in calls if is_checks(c)]

    # The two parties are Ann Lee and Jeff Ader: check the party batch names.
    batches = field(result, "batches")
    party = [b for b in batches if field(b, "entity") == "party"]
    assert len(party) == 1
    columns = list(field(party[0], "columns"))
    party_names = sorted(r[columns.index("name")] for r in field(party[0], "rows"))
    assert party_names == ["Ann Lee", "Jeff Ader"]