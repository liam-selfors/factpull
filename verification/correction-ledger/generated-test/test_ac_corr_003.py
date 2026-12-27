# hotdocs-criterion: sha256:780414c4b2d167b01a2085f06a5904fc06082a2fa94343a6b5dc2ad9c1953080
import json

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FIELD_ORDER = [
    "correction_id",
    "verb",
    "actor",
    "corrected_at",
    "note",
    "target",
    "source_id",
    "stated_value",
    "value",
    "status",
    "reason",
]

FIELD_TYPES = {
    "correction_id": "string",
    "verb": "string",
    "actor": "string",
    "corrected_at": "timestamp_tz",
    "note": "string",
    "target": "string",
    "source_id": "string",
    "stated_value": "string",
    "value": "string",
    "status": "string",
    "reason": "string",
}

NULLABLE = {"note", "stated_value", "value", "reason"}


def _target():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m1",
        "quote": "Acme revenue was 10000 this year",
        "stated_value": "10000",
        "entity_name": "Acme",
        "attribute": "revenue",
        "entity_type": None,
    }


def _record_c():
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "target": _target(),
        "value": "1000",
    }


def test_entity_type_is_the_correction_table():
    et = correction_ledger.entity_type()
    assert field(et, "name") == "correction"
    assert field(et, "description") is None
    assert list(field(et, "source_ids")) == []
    assert list(field(et, "primary_key")) == ["correction_id"]

    fields = list(field(et, "fields"))
    names = [field(f, "name") for f in fields]
    assert names == FIELD_ORDER

    by_name = {field(f, "name"): f for f in fields}
    for name in FIELD_ORDER:
        f = by_name[name]
        assert field(f, "type") == FIELD_TYPES[name], name
        if name in NULLABLE:
            assert field(f, "nullable") is True, name
        else:
            assert field(f, "nullable") is False, name

    assert list(field(by_name["verb"], "accepted_values")) == list(correction_ledger.VERBS)
    assert list(field(by_name["status"], "accepted_values")) == list(correction_ledger.STATUSES)


def test_batch_of_one_status_row():
    record = _record_c()
    row = correction_ledger.status_row(record, "applied", None)
    rb = correction_ledger.batch([row])

    assert field(rb, "entity") == "correction"
    assert list(field(rb, "columns")) == FIELD_ORDER
    assert list(field(rb, "types")) == [FIELD_TYPES[n] for n in FIELD_ORDER]

    rows = [list(r) for r in field(rb, "rows")]
    expected_target = json.dumps(_target(), sort_keys=True)
    assert rows == [
        [
            "x1",
            "source_wrong",
            "person:liam",
            "2026-12-26T10:00:00Z",
            "per invoice",
            expected_target,
            "b.eml",
            "10000",
            "1000",
            "applied",
            None,
        ]
    ]
    assert list(field(rb, "provenance")) == []