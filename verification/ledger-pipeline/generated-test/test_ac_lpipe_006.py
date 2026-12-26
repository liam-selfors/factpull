# hotdocs-criterion: sha256:4096aa014c53d95f3dbcd06c48ac791aeacc1bfad4cd521788c671b637aaa7b4
"""AC-LPIPE-006: record_and_detect runs party resolution and the cross-source check."""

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
        {
            "source_id": "sources/spec.csv",
            "entity": "spec",
            "columns": ["item", "choice"],
            "rows": [["case material", "rubber"]],
        },
    ]
    return extraction, participants, entities, tables


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        prompt = args[0] if len(args) > 0 else kwargs.get("prompt")
        lines = args[1] if len(args) > 1 else kwargs.get("lines", kwargs.get("text"))
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        calls.append({"prompt": prompt, "lines": lines, "schema": schema, "kwargs": dict(kwargs)})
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


def is_checks(c):
    schema = c["schema"] or {}
    return "checks" in schema.get("properties", {})


def run(d, with_tables):
    d.mkdir(parents=True, exist_ok=True)
    extraction, participants, entities, tables = make_inputs()
    stub, calls = make_stub()
    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        participants=participants,
        entities=entities,
    )
    if with_tables:
        kwargs["tables"] = tables
    result = ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)
    return result, calls


def batch_for(result, entity):
    found = [b for b in field(result, "batches") if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def test_cross_source_with_tables_and_parties_without(tmp_path):
    result, calls = run(tmp_path / "first", True)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = [c for c in calls if is_checks(c)]
    assert len(checks) == 1
    text = str(checks[0]["prompt"]) + "\n" + str(checks[0]["lines"])
    assert '(said: "plastic")' in text

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    disc = batch_for(result, "discrepancy")
    cols = list(field(disc, "columns"))
    rows = list(field(disc, "rows"))
    assert len(rows) == 1
    assert rows[0][cols.index("kind")] == "cross_source"
    assert rows[0][cols.index("claim_key")] == CLAIM_KEY

    # Fresh directory, no tables.
    result2, calls2 = run(tmp_path / "second", False)
    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    assert not [c for c in calls2 if is_checks(c)]

    party = batch_for(result2, "party")
    pcols = list(field(party, "columns"))
    prow_names = sorted(r[pcols.index("name")] for r in field(party, "rows"))
    assert prow_names == ["Ann Lee", "Jeff Ader"]