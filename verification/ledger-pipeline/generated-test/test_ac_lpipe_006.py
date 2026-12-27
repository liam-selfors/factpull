# hotdocs-criterion: sha256:b55607aab97ac14cb03955b82af23f93d525776c94e0f93d4dab8cbdf2b29490
import json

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


PARTICIPANTS = [
    {"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}
]
ENTITIES = [
    {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
]
TABLES = [
    {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {
        "source_id": "sources/spec.csv",
        "entity": "spec",
        "columns": ["item", "choice"],
        "rows": [["case material", "rubber"]],
    },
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


def schema_of(call_entry):
    args, kwargs = call_entry
    schema = kwargs.get("schema")
    if schema is None and len(args) >= 3:
        schema = args[2]
    return schema if isinstance(schema, dict) else {}


def text_of(call_entry):
    args, kwargs = call_entry
    parts = [a for a in args if isinstance(a, str)]
    for key in ("prompt", "lines", "text", "user"):
        if isinstance(kwargs.get(key), str):
            parts.append(kwargs[key])
    return "\n".join(parts)


def is_checks(call_entry):
    return "checks" in schema_of(call_entry).get("properties", {})


def run(d, stub, tables):
    extraction = {
        "source_id": "a",
        "pass_no": 1,
        "prompt_version": "p",
        "facts": [[make_fact(), None]],
    }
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


def find_batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def test_ac_lpipe_006(tmp_path):
    d = tmp_path / "d1"
    d.mkdir()
    stub, calls = make_stub()
    result = run(d, stub, TABLES)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks_calls = [c for c in calls if is_checks(c)]
    assert len(checks_calls) == 1
    assert '(said: "plastic")' in text_of(checks_calls[0])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batch = find_batch(field(result, "batches"), "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    # Same call in a fresh directory, without tables.
    d2 = tmp_path / "d2"
    d2.mkdir()
    stub2, calls2 = make_stub()
    result2 = run(d2, stub2, None)

    assert field(result2, "parties") == 2
    party_batch = find_batch(field(result2, "batches"), "party")
    pcols = list(field(party_batch, "columns"))
    pnames = sorted(r[pcols.index("name")] for r in field(party_batch, "rows"))
    assert pnames == ["Ann Lee", "Jeff Ader"]
    assert field(result2, "open") == 0
    assert not [c for c in calls2 if is_checks(c)]