# hotdocs-criterion: sha256:5bb5278b294759257d848beca8a1a26f3ef513cfafb304c9f1ff06ea6e8bae59
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_claim(claim_key, kind, entity_type, entity_name, subject=None, current_value=None):
    return types.SimpleNamespace(
        claim_key=claim_key,
        kind=kind,
        entity_type=entity_type,
        entity_name=entity_name,
        subject=subject,
        current_value=current_value,
    )


class Stub:
    def __init__(self):
        self.calls = []

    def __call__(self, system, prompt, schema, *, model, cache_dir=None):
        self.calls.append(
            {"system": system, "prompt": prompt, "schema": schema, "model": model, "cache_dir": cache_dir}
        )
        return {"checks": []}


T1 = {
    "source_id": "sources/spec.csv",
    "entity": "spec",
    "columns": ["item", "choice"],
    "rows": [["case material", "rubber"], ["power source", "kinetic and battery"], ["fan", "none"]],
}

T2 = {
    "source_id": "sources/deals.csv",
    "entity": "deals",
    "columns": ["deal", "originator", "value"],
    "rows": [["Central Maine Power", "Ader, Jeff", "5000000"], ["NEPOOL ICAP sale", "Ader, Jeff", "40000"]],
}

PARTIES = [
    {
        "kind": "person",
        "members": [
            {"member_kind": "entity", "member_ref": "1", "name": "Jeff Ader"},
            {"member_kind": "table_row", "member_ref": "deals:2:originator", "name": "Ader, Jeff"},
        ],
    }
]


def make_claims():
    return [
        make_claim("k1", "attribute", "decision", "Case material", subject="value", current_value="plastic"),
        make_claim("k2", "entity", "action_item", "reallocate Central Maine Power value to Llodra"),
        make_claim("k3", "entity", "person", "Jeff Ader"),
        make_claim("k4", "relationship", "decision", "Case material", subject="owned_by"),
        make_claim("k5", "entity", "open_question", "power source choice"),
        make_claim("k6", "entity", "decision", "Empower sources"),
        make_claim("k7", "entity", "risk", "rubber"),
        make_claim("k8", "entity", "decision", "fan speed"),
    ]


def test_label_columns():
    assert list(cross_checker.label_columns([["a1", None], ["b2", "x"]], 2)) == [0, 1]
    assert list(cross_checker.label_columns([["", None]], 2)) == []
    assert list(cross_checker.label_columns([["Yes"], ["yes"]], 1)) == []
    assert list(cross_checker.label_columns([["12", "a"]], 1)) == []


def test_find_cross_source_candidates_and_prompt():
    stub = Stub()
    result = cross_checker.find_cross_source(
        make_claims(), [T1, T2], PARTIES, model="m", call=stub, cache_dir="c"
    )
    assert list(result) == []
    assert len(stub.calls) == 1
    call = stub.calls[0]
    expected = "\n".join(
        [
            '1. Claim: decision "Case material": value = plastic | Row 1 of spec (sources/spec.csv): item=case material; choice=rubber',
            '2. Claim: action_item "reallocate Central Maine Power value to Llodra" | Row 1 of deals (sources/deals.csv): deal=Central Maine Power; originator=Ader, Jeff; value=5000000',
            '3. Claim: person "Jeff Ader" | Row 2 of deals (sources/deals.csv): deal=NEPOOL ICAP sale; originator=Ader, Jeff; value=40000',
            '4. Claim: risk "rubber" | Row 1 of spec (sources/spec.csv): item=case material; choice=rubber',
        ]
    )
    assert call["system"] == cross_checker.CHECK_PROMPT
    assert call["prompt"] == expected
    assert call["schema"] == cross_checker.CHECK_SCHEMA
    assert call["model"] == "m"
    assert call["cache_dir"] == "c"


def test_find_cross_source_max_rows():
    table = {
        "source_id": "s",
        "entity": "t",
        "columns": ["name"],
        "rows": [["widget1"], ["widget2"], ["widget3"], ["widget4"], ["widget5"], ["widget6"]],
    }
    claim = make_claim("kw", "entity", "decision", "widget1 widget2 widget3 widget4 widget5 widget6")
    stub = Stub()
    result = cross_checker.find_cross_source([claim], [table], [], model="m", call=stub)
    assert list(result) == []
    assert len(stub.calls) == 1
    lines = stub.calls[0]["prompt"].split("\n")
    assert len(lines) == 5
    for i, line in enumerate(lines, start=1):
        assert line == (
            str(i)
            + '. Claim: decision "widget1 widget2 widget3 widget4 widget5 widget6" | Row '
            + str(i)
            + " of t (s): name=widget"
            + str(i)
        )


def test_find_cross_source_no_model_makes_no_call():
    stub = Stub()
    result = cross_checker.find_cross_source(make_claims(), [T1, T2], PARTIES, model=None, call=stub)
    assert list(result) == []
    assert stub.calls == []