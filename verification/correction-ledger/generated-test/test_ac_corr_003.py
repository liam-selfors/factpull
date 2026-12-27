# hotdocs-criterion: sha256:451169978845b31c89a0f595b1f60af4e23fdf72d1bc8869c90b77b350841f8b
"""AC-CORR-003: entity_type and batch give the correction table as the interface states."""

import json

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TARGET = {
    "kind": "statement",
    "source_id": "b.eml",
    "message_id": "m1",
    "quote": "Revenue was 10,000 last year.",
    "stated_value": "10000",
    "entity_name": "Acme",
    "attribute": "revenue",
    "entity_type": None,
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


def test_entity_type_is_the_correction_table(tmp_path):
    et = correction_ledger.entity_type(repo_root=str(tmp_path))
    assert field(et, "name") == "correction"
    assert field(et, "description") is None
    assert list(field(et, "source_ids")) == []
    assert list(field(et, "primary_key")) == ["correction_id"]

    fields = list(field(et, "fields"))
    assert [field(f, "name") for f in fields] == [e[0] for e in EXPECTED_FIELDS]
    for f, (name, typ, nullable, accepted) in zip(fields, EXPECTED_FIELDS):
        assert field(f, "type") == typ, name
        assert bool(field(f, "nullable")) is nullable, name
        values = field(f, "accepted_values")
        if accepted == "VERBS":
            assert values is not None
            assert list(values) == list(correction_ledger.VERBS)
        elif accepted == "STATUSES":
            assert values is not None
            assert list(values) == list(correction_ledger.STATUSES)
        else:
            assert values is None, name


def test_batch_of_one_status_row(tmp_path):
    row = correction_ledger.status_row(RECORD_C, "applied", None)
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
            json.dumps(TARGET, sort_keys=True),
            "b.eml",
            "10000",
            "1000",
            "applied",
            None,
        ]
    ]
    assert list(field(rb, "provenance")) == []