# hotdocs-criterion: sha256:c359d0d1b612386110db187824dfcbca2631360e0d24074c4d6b1703cf79d596
import json

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TARGET = {
    "kind": "statement",
    "source_id": "b.eml",
    "message_id": "m1",
    "quote": "Acme's revenue was 10,000 last year.",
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

EXPECTED_NAMES = [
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

NULLABLE = {"note", "stated_value", "value", "reason"}


def test_entity_type_describes_correction_table(tmp_path):
    et = correction_ledger.entity_type(repo_root=str(tmp_path))
    assert field(et, "name") == "correction"
    fields = list(field(et, "fields"))
    names = [field(f, "name") for f in fields]
    assert names == EXPECTED_NAMES
    assert list(field(et, "primary_key")) == ["correction_id"]
    by_name = {field(f, "name"): f for f in fields}
    assert list(field(by_name["verb"], "accepted_values")) == list(correction_ledger.VERBS)
    assert list(field(by_name["status"], "accepted_values")) == list(correction_ledger.STATUSES)
    for name in EXPECTED_NAMES:
        nullable = field(by_name[name], "nullable")
        if name in NULLABLE:
            assert nullable is True, name
        else:
            assert nullable is False, name


def test_batch_has_one_row_from_status_row_and_no_provenance(tmp_path):
    row = correction_ledger.status_row(RECORD_C, "applied", None)
    rb = correction_ledger.batch([row], repo_root=str(tmp_path))
    rows = [list(r) for r in field(rb, "rows")]
    expected = [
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
    assert rows == [expected]
    assert list(field(rb, "provenance")) == []