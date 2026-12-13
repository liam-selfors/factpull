# hotdocs-criterion: sha256:60dd67a1359732f621e7964f1e638aa67aea9c4aff2c53ecd11d67a9df29dd0e
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FINDING_KEYS = ("claim_key", "source_id", "entity", "row", "column", "value", "confidence")


def normalize(findings):
    return [{k: field(f, k) for k in FINDING_KEYS} for f in findings]


def make_table():
    return {
        "source_id": "sources/spec.csv",
        "entity": "spec",
        "columns": ["item", "choice", "note"],
        "rows": [["case material", "rubber", None], ["power source", "battery", None]],
    }


def make_claims():
    c1 = types.SimpleNamespace(
        claim_key="k1",
        kind="attribute",
        entity_type="decision",
        entity_name="Case material",
        subject="value",
        current_value="plastic",
    )
    c2 = types.SimpleNamespace(
        claim_key="k2",
        kind="entity",
        entity_type="decision",
        entity_name="power source",
        subject=None,
        current_value="true",
    )
    return c1, c2


RESPONSE = {
    "checks": [
        {"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9},
        {"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.95},
        {"n": 2, "verdict": "agrees", "column": "choice", "confidence": 0.9},
        {"n": 2, "verdict": "disagrees", "column": "note", "confidence": 0.9},
        {"n": 2, "verdict": "disagrees", "column": "colour", "confidence": 0.9},
        {"n": 2, "verdict": "disagrees", "column": "choice", "confidence": 0.6},
        {"n": 3, "verdict": "disagrees", "column": "choice", "confidence": 0.9},
        {"n": 2, "verdict": "disagrees", "column": "choice", "confidence": 0.7},
    ]
}


class Stub:
    def __init__(self):
        self.calls = []

    def __call__(self, system, prompt, schema, *, model, cache_dir=None):
        self.calls.append(
            {"system": system, "prompt": prompt, "schema": schema, "model": model, "cache_dir": cache_dir}
        )
        return {"checks": [dict(c) for c in RESPONSE["checks"]]}


def test_findings_returned_exactly():
    c1, c2 = make_claims()
    stub = Stub()
    result = cross_checker.find_cross_source([c1, c2], [make_table()], [], model="m", call=stub)
    assert len(stub.calls) == 1
    assert stub.calls[0]["system"] == cross_checker.CHECK_PROMPT
    assert stub.calls[0]["schema"] == cross_checker.CHECK_SCHEMA
    assert stub.calls[0]["model"] == "m"
    assert list(result) == list(result)  # materialize
    assert len(result) == 2
    assert normalize(result) == [
        {
            "claim_key": "k1",
            "source_id": "sources/spec.csv",
            "entity": "spec",
            "row": 1,
            "column": "choice",
            "value": "rubber",
            "confidence": 0.9,
        },
        {
            "claim_key": "k2",
            "source_id": "sources/spec.csv",
            "entity": "spec",
            "row": 2,
            "column": "choice",
            "value": "battery",
            "confidence": 0.7,
        },
    ]
    for f in result:
        if isinstance(f, dict):
            assert set(f.keys()) == set(FINDING_KEYS)


def test_prompt_lines_with_quote():
    c1, c2 = make_claims()
    stub = Stub()
    cross_checker.find_cross_source(
        [c1, c2], [make_table()], [], model="m", call=stub, quotes={"k1": "We used plastic."}
    )
    assert len(stub.calls) == 1
    expected = (
        "1. Claim: decision \"Case material\": value = plastic (said: \"We used plastic.\") "
        "| Row 1 of spec (sources/spec.csv): item=case material; choice=rubber\n"
        "2. Claim: decision \"power source\" "
        "| Row 2 of spec (sources/spec.csv): item=power source; choice=battery"
    )
    assert stub.calls[0]["prompt"] == expected


def test_no_claims_no_call():
    stub = Stub()
    result = cross_checker.find_cross_source([], [make_table()], [], model="m", call=stub)
    assert list(result) == []
    assert stub.calls == []