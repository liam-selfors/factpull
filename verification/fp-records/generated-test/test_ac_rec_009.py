# hotdocs-criterion: sha256:082da6148bc6b98ac50afe876c2046fa6db89e5cffd1f0b8a716a66aa6f3565b
"""AC-REC-009: *_from_dict raises RecordFormatError naming the offending key
for closed-set violations and wrongly typed values (R-REC-004)."""

import copy

import pytest

import fp_records


def _location():
    return {
        "row": None,
        "column": None,
        "pointer": None,
        "start": 0,
        "end": 15,
        "page": None,
    }


def _evidence():
    return {
        "source_id": "sources/memo.md",
        "location": _location(),
        "quote": "Jane Doe as CFO",
        "confidence": 0.9,
    }


def _attribute_fact():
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
        "evidence": _evidence(),
    }


def _source():
    return {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "a" * 64,
        "media_type": "text/csv",
        "meta": {},
    }


def _model():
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


def _chunk():
    text = "Acme Corp hired Jane Doe as CFO."
    return {
        "source_id": "sources/memo.md",
        "index": 0,
        "start": 0,
        "end": len(text),
        "text": text,
        "page": None,
    }


def test_baselines_are_valid():
    # Sanity: the unmodified dicts parse, so each failure below is caused
    # only by the single change it makes.
    fp_records.fact_from_dict(_attribute_fact())
    fp_records.source_from_dict(_source())
    fp_records.model_from_dict(_model())
    fp_records.chunk_from_dict(_chunk())


def test_fact_value_type_outside_closed_set():
    d = _attribute_fact()
    d["value_type"] = "money"
    with pytest.raises(fp_records.RecordFormatError) as exc:
        fp_records.fact_from_dict(d)
    assert "value_type" in str(exc.value)


def test_fact_evidence_confidence_wrong_type():
    d = _attribute_fact()
    d["evidence"] = copy.deepcopy(d["evidence"])
    d["evidence"]["confidence"] = "high"
    with pytest.raises(fp_records.RecordFormatError) as exc:
        fp_records.fact_from_dict(d)
    assert "confidence" in str(exc.value)


def test_source_kind_outside_closed_set():
    d = _source()
    d["kind"] = "blob"
    with pytest.raises(fp_records.RecordFormatError) as exc:
        fp_records.source_from_dict(d)
    assert "kind" in str(exc.value)


def test_model_first_field_missing_type():
    d = _model()
    del d["entity_types"][0]["fields"][0]["type"]
    with pytest.raises(fp_records.RecordFormatError) as exc:
        fp_records.model_from_dict(d)
    assert "type" in str(exc.value)


def test_chunk_start_wrong_type():
    d = _chunk()
    d["start"] = "0"
    with pytest.raises(fp_records.RecordFormatError) as exc:
        fp_records.chunk_from_dict(d)
    assert "start" in str(exc.value)


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)