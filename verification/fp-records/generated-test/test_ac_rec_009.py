# hotdocs-criterion: sha256:2c549c0f7b62f20df72a1f6c93b877c9a88fdf83bdaf316d5de0151ad6fc608b
"""AC-REC-009: *_from_dict raises RecordFormatError naming the offending key."""

import copy

import pytest

import fp_records


def valid_location_dict():
    return {
        "row": None,
        "column": None,
        "pointer": None,
        "start": 0,
        "end": 15,
        "page": None,
    }


def valid_evidence_dict():
    return {
        "source_id": "sources/memo.md",
        "location": valid_location_dict(),
        "quote": "Jane Doe as CFO",
        "confidence": 0.9,
    }


def valid_attribute_fact_dict():
    return {
        "kind": "attribute",
        "entity_type": "person",
        "entity_name": "Jane Doe",
        "attribute": "job_title",
        "value": "CFO",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": valid_evidence_dict(),
    }


def valid_entity_fact_dict():
    return {
        "kind": "entity",
        "entity_type": "company",
        "entity_name": "Acme Corp",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "sources/memo.md",
            "location": {
                "row": None,
                "column": None,
                "pointer": None,
                "start": 0,
                "end": 9,
                "page": None,
            },
            "quote": "Acme Corp",
            "confidence": 0.92,
        },
    }


def valid_source_dict():
    return {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "media_type": "text/csv",
        "meta": {},
    }


def valid_model_dict():
    return {
        "entity_types": [
            {
                "name": "customer",
                "description": "A customer.",
                "primary_key": ["customer_id"],
                "fields": [
                    {
                        "name": "customer_id",
                        "type": "bigint",
                        "nullable": False,
                        "description": "",
                        "accepted_values": None,
                    },
                    {
                        "name": "email",
                        "type": "string(320)",
                        "nullable": True,
                        "description": "",
                        "accepted_values": None,
                    },
                ],
                "source_ids": ["sources/customers.csv"],
            }
        ],
        "relationships": [
            {
                "name": "orders_customer",
                "from_entity": "orders",
                "from_fields": ["customer_id"],
                "to_entity": "customer",
                "to_fields": ["customer_id"],
                "nullable": False,
            }
        ],
    }


def valid_chunk_dict():
    text = "Acme Corp hired Jane Doe as CFO."
    return {
        "source_id": "sources/memo.md",
        "index": 0,
        "start": 0,
        "end": len(text),
        "text": text,
        "page": None,
    }


def test_baseline_dicts_are_accepted():
    # Sanity check: the unmodified dicts are valid, so each failure below is
    # caused by the single mutation under test.
    fp_records.fact_from_dict(valid_attribute_fact_dict())
    fp_records.fact_from_dict(valid_entity_fact_dict())
    fp_records.source_from_dict(valid_source_dict())
    fp_records.model_from_dict(valid_model_dict())
    fp_records.chunk_from_dict(valid_chunk_dict())


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)


def test_fact_value_type_outside_closed_set():
    d = valid_attribute_fact_dict()
    d["value_type"] = "money"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.fact_from_dict(d)
    assert "value_type" in str(excinfo.value)


def test_fact_evidence_confidence_wrong_type():
    d = valid_entity_fact_dict()
    d["evidence"]["confidence"] = "high"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.fact_from_dict(d)
    assert "confidence" in str(excinfo.value)


def test_attribute_fact_evidence_confidence_wrong_type():
    d = valid_attribute_fact_dict()
    d["evidence"]["confidence"] = "high"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.fact_from_dict(d)
    assert "confidence" in str(excinfo.value)


def test_source_kind_outside_closed_set():
    d = valid_source_dict()
    d["kind"] = "blob"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)
    assert "kind" in str(excinfo.value)


def test_model_first_field_missing_type():
    d = valid_model_dict()
    del d["entity_types"][0]["fields"][0]["type"]
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.model_from_dict(d)
    assert "type" in str(excinfo.value)


def test_chunk_start_wrong_type():
    d = valid_chunk_dict()
    d["start"] = "0"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.chunk_from_dict(d)
    assert "start" in str(excinfo.value)


def test_input_dicts_are_independent_copies():
    # Guard against helper aliasing: each builder returns a fresh dict.
    a = valid_attribute_fact_dict()
    b = copy.deepcopy(a)
    a["evidence"]["confidence"] = "high"
    assert valid_attribute_fact_dict() == b