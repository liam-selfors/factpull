# hotdocs-criterion: sha256:029051f3a9a424769330dc7e104c3dcfa6a33e79a0211275c0d51cfec36dabc5
"""AC-CORR-003: the correction table's entity type and batch."""

import json

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED_FIELDS = [
    # name, type, nullable, accepted_values ("VERBS"/"STATUSES"/None)
    ("correction_id", "string", False, None),
    ("verb", "string", False, "VERBS"),
    ("actor", "string", False, None),
    ("corrected_at", "timestamp_tz", False, None),
    ("note", "string", True, None),
    ("target", "string", False, None),
    ("source_id", "string", False, None),
    ("stated_value", "string", True, None),
    ("value", "string", True, None),
    ("status", "string", False, "STATUSES"),
    ("reason", "string", True, None),
]


def _target():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "claim_id": "c1",
        "message_id": "m1",
        "stated_value": "10000",
        "quote": "the fee is 10000",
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


def test_entity_type_is_the_correction_table(tmp_path):
    et = correction_ledger.entity_type(repo_root=str(tmp_path))

    assert field(et, "name") == "correction"
    assert field(et, "description") is None
    assert list(field(et, "source_ids")) == []
    assert list(field(et, "primary_key")) == ["correction_id"]

    fields = list(field(et, "fields"))
    names = [field(f, "name") for f in fields]
    assert names == [e[0] for e in EXPECTED_FIELDS]

    for f, (name, ftype, nullable, accepted) in zip(fields, EXPECTED_FIELDS):
        assert field(f, "type") == ftype, name
        assert bool(field(f, "nullable")) is nullable, name
        got = field(f, "accepted_values")
        if accepted is None:
            assert got is None, name
        else:
            expected = getattr(correction_ledger, accepted)
            assert got is not None, name
            assert list(got) == list(expected), name


def test_batch_of_status_row_for_record_c(tmp_path):
    record = _record_c()
    row = correction_ledger.status_row(record, "applied", None)
    rb = correction_ledger.batch([row], repo_root=str(tmp_path))

    assert field(rb, "entity") == "correction"
    assert list(field(rb, "columns")) == [e[0] for e in EXPECTED_FIELDS]
    assert list(field(rb, "types")) == [e[1] for e in EXPECTED_FIELDS]

    rows = [list(r) for r in field(rb, "rows")]
    assert rows == [
        [
            "x1",
            "source_wrong",
            "person:liam",
            "2026-12-26T10:00:00Z",
            "per invoice",
            json.dumps(_target(), sort_keys=True),
            "b.eml",
            "10000",
            "1000",
            "applied",
            None,
        ]
    ]

    assert list(field(rb, "provenance")) == []