# hotdocs-criterion: sha256:c90864392683c2a9d63b8163cf2ebe9e62ff06338fcb0081278e52ac76f6c6a7
import json

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TARGET = {
    "kind": "statement",
    "source_id": "b.eml",
    "claim_id": "c1",
    "message_id": "m1",
    "stated_value": "10000",
    "quote": "The invoice total was 10000.",
}

RECORD_C = {
    "correction_id": "x1",
    "at": "2026-12-26T10:00:00Z",
    "action": "corrected",
    "actor": "person:liam",
    "note": "per invoice",
    "verb": "source_wrong",
    "target": TARGET,
    "value": "1000",
}

EXPECTED_FIELDS = [
    ("correction_id", "string", False),
    ("verb", "string", False),
    ("actor", "string", False),
    ("corrected_at", "timestamp_tz", False),
    ("note", "string", True),
    ("target", "string", False),
    ("source_id", "string", False),
    ("stated_value", "string", True),
    ("value", "string", True),
    ("status", "string", False),
    ("reason", "string", True),
]


def test_entity_type_describes_correction_table():
    et = correction_ledger.entity_type()
    assert field(et, "name") == "correction"
    assert field(et, "description") is None
    assert list(field(et, "source_ids")) == []
    assert list(field(et, "primary_key")) == ["correction_id"]

    fields = list(field(et, "fields"))
    names = [field(f, "name") for f in fields]
    assert names == [n for n, _, _ in EXPECTED_FIELDS]

    for f, (name, typ, nullable) in zip(fields, EXPECTED_FIELDS):
        assert field(f, "type") == typ, name
        assert bool(field(f, "nullable")) is nullable, name
        accepted = field(f, "accepted_values")
        if name == "verb":
            assert list(accepted) == list(correction_ledger.VERBS)
        elif name == "status":
            assert list(accepted) == list(correction_ledger.STATUSES)
        else:
            assert accepted is None, name


def test_batch_has_one_row_and_no_provenance():
    row = correction_ledger.status_row(RECORD_C, "applied", None)
    b = correction_ledger.batch([row])

    assert field(b, "entity") == "correction"
    assert list(field(b, "columns")) == [n for n, _, _ in EXPECTED_FIELDS]
    assert list(field(b, "types")) == [t for _, t, _ in EXPECTED_FIELDS]

    rows = [list(r) for r in field(b, "rows")]
    assert rows == [
        [
            "x1",
            "source_wrong",
            "person:liam",
            "2026-12-26T10:00:00Z",
            "per invoice",
            json.dumps(TARGET, sort_keys=True),
            "b.eml",
            "10000",
            "1000",
            "applied",
            None,
        ]
    ]
    assert list(field(b, "provenance")) == []