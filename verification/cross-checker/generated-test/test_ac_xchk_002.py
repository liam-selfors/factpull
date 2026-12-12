# hotdocs-criterion: sha256:6218cd9941ad83b9b102123a60afda172660c4eb93cc60ad86e8e1a524321221
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KEYS = ("claim_key", "source_id", "entity", "row", "column", "value", "confidence")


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


def make_stub():
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        calls.append({"system": system, "prompt": prompt, "schema": schema, "model": model, "cache_dir": cache_dir})
        return {"checks": [dict(c) for c in RESPONSE["checks"]]}

    return stub, calls


def normalize(findings):
    return [{k: field(f, k) for k in KEYS} for f in findings]


def test_find_cross_source_returns_filtered_findings():
    c1, c2 = make_claims()
    stub, calls = make_stub()

    result = cross_checker.find_cross_source([c1, c2], [make_table()], [], model="m", call=stub)

    assert len(calls) == 1
    assert calls[0]["model"] == "m"

    expected = [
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
    result = list(result)
    assert len(result) == 2
    assert normalize(result) == expected
    for f in result:
        if isinstance(f, dict):
            assert set(f.keys()) == set(KEYS)


def test_find_cross_source_no_claims_makes_no_call():
    stub, calls = make_stub()

    result = cross_checker.find_cross_source([], [make_table()], [], model="m", call=stub)

    assert list(result) == []
    assert calls == []