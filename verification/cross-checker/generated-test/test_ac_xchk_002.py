# hotdocs-criterion: sha256:15c868feb40ebc827977d5ad95e1b6bca2be82d8e369c09f584e8ee1955545fc
import types

import cross_checker


FINDING_KEYS = ("claim_key", "source_id", "entity", "row", "column", "value", "confidence")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def as_dicts(findings):
    return [{k: field(f, k) for k in FINDING_KEYS} for f in findings]


def test_ac_xchk_002_findings():
    c1, c2 = make_claims()
    stub = Stub()
    result = cross_checker.find_cross_source([c1, c2], [make_table()], [], model="m", call=stub)
    assert isinstance(result, list)
    assert as_dicts(result) == [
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
    assert len(stub.calls) == 1
    call = stub.calls[0]
    assert call["system"] == cross_checker.CHECK_PROMPT
    assert call["schema"] == cross_checker.CHECK_SCHEMA
    assert call["model"] == "m"
    assert call["cache_dir"] is None


def test_ac_xchk_002_prompt_with_quotes():
    c1, c2 = make_claims()
    stub = Stub()
    cross_checker.find_cross_source(
        [c1, c2], [make_table()], [], model="m", call=stub, quotes={"k1": "We used plastic."}
    )
    assert len(stub.calls) == 1
    expected = (
        "1. Claim: decision \"Case material\": value = plastic (said: \"We used plastic.\") | "
        "Row 1 of spec (sources/spec.csv): item=case material; choice=rubber\n"
        "2. Claim: decision \"power source\" | "
        "Row 2 of spec (sources/spec.csv): item=power source; choice=battery"
    )
    assert stub.calls[0]["prompt"] == expected


def test_ac_xchk_002_no_claims_no_call():
    stub = Stub()
    result = cross_checker.find_cross_source([], [make_table()], [], model="m", call=stub)
    assert list(result) == []
    assert stub.calls == []