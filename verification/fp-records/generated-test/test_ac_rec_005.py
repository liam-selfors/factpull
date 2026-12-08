# hotdocs-criterion: sha256:c7e122a1f5cd96964f6c91d1aa8dc52312109754d2483e3deef3f7b89e67410e
"""AC-REC-005: read_facts and source_from_dict raise RecordFormatError naming the bad key."""

import json

import pytest

import fp_records


def _evidence():
    return {
        "source_id": "sources/memo.md",
        "location": {
            "row": None,
            "column": None,
            "pointer": None,
            "start": 0,
            "end": 8,
            "page": None,
        },
        "quote": "Jane Doe",
        "confidence": 0.9,
    }


def _entity_fact(kind):
    return {
        "kind": kind,
        "entity_type": "person",
        "entity_name": "Jane Doe",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def test_read_facts_rejects_out_of_set_kind_on_line_2(tmp_path):
    path = tmp_path / "facts.jsonl"
    lines = [
        json.dumps(_entity_fact("entity"), ensure_ascii=False),
        json.dumps(_entity_fact("opinion"), ensure_ascii=False),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.read_facts(str(path))

    message = str(excinfo.value)
    assert "kind" in message
    assert "line 2" in message


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)


def test_source_from_dict_rejects_missing_content_hash():
    d = {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "media_type": "text/csv",
        "meta": {},
    }
    del d["content_hash"]

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)

    assert "content_hash" in str(excinfo.value)