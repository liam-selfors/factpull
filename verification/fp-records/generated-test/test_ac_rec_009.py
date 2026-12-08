# hotdocs-criterion: sha256:4baac08e19d920ee94914df7803305d2b614d8482a939ea2d3e44438186c2296
import copy

import pytest

import fp_records


def valid_location():
    return {"row": None, "column": None, "pointer": None, "start": 0, "end": 15, "page": None}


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
        "content_hash": "a" * 64,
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
                    {"name": "customer_id", "type": "bigint", "nullable": False,
                     "description": "", "accepted_values": None},
                    {"name": "email", "type": "string(320)", "nullable": True,
                     "description": "", "accepted_values": None},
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
    text = "Acme Corp hired Jane Doe"
    return {
        "source_id": "sources/memo.md",
        "index": 0,
        "start": 0,
        "end": len(text),
        "text": text,
        "page": None,
    }


def test_valid_dicts_parse():
    # Sanity: the unmodified dicts are accepted, so failures below come from the mutation.
    fp_records.fact_from_dict(copy.deepcopy(valid_attribute_fact()))
    fp_records.source_from_dict(copy.deepcopy(valid_source()))
    fp_records.model_from_dict(copy.deepcopy(valid_model()))
    fp_records.chunk_from_dict(copy.deepcopy(valid_chunk()))


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)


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