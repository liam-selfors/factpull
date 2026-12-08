# hotdocs-criterion: sha256:d3d0e09f630cb287713548db763f5a4e0f3d19af9a9f778d9465edec2e2e6fe8
import copy

import pytest

import fp_records


def valid_location():
    return {
        "row": None,
        "column": None,
        "pointer": None,
        "start": 0,
        "end": 15,
        "page": None,
    }


def valid_evidence():
    return {
        "source_id": "sources/memo.md",
        "location": valid_location(),
        "quote": "Jane Doe as CFO",
        "confidence": 0.9,
    }


def valid_attribute_fact():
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
        "evidence": valid_evidence(),
    }


def valid_source():
    return {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "media_type": "text/csv",
        "meta": {},
    }


def valid_model():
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


def valid_chunk():
    return {
        "source_id": "sources/memo.md",
        "index": 0,
        "start": 0,
        "end": 9,
        "text": "Acme Corp",
        "page": None,
    }


def test_baseline_dicts_are_valid():
    fp_records.fact_from_dict(copy.deepcopy(valid_attribute_fact()))
    fp_records.source_from_dict(copy.deepcopy(valid_source()))
    fp_records.model_from_dict(copy.deepcopy(valid_model()))
    fp_records.chunk_from_dict(copy.deepcopy(valid_chunk()))


def test_fact_value_type_outside_closed_set():
    d = valid_attribute_fact()
    d["value_type"] = "money"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.fact_from_dict(d)
    assert "value_type" in str(excinfo.value)


def test_fact_evidence_confidence_wrong_type():
    d = valid_attribute_fact()
    d["evidence"]["confidence"] = "high"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.fact_from_dict(d)
    assert "confidence" in str(excinfo.value)


def test_source_kind_outside_closed_set():
    d = valid_source()
    d["kind"] = "blob"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)
    assert "kind" in str(excinfo.value)


def test_model_first_field_missing_type():
    d = valid_model()
    del d["entity_types"][0]["fields"][0]["type"]
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.model_from_dict(d)
    assert "type" in str(excinfo.value)


def test_chunk_start_wrong_type():
    d = valid_chunk()
    d["start"] = "0"
    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.chunk_from_dict(d)
    assert "start" in str(excinfo.value)


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)