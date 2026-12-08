# hotdocs-criterion: sha256:0104204c61f00f195e14f3729c3880c70c09dc7323ee11586833a0b4ab26d10d
"""AC-REC-009: *_from_dict functions raise RecordFormatError naming the bad key.

Covers: R-REC-004
"""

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
    text = "Acme Corp hired Jane Doe as CFO."
    return {
        "source_id": "sources/memo.md",
        "index": 0,
        "start": 0,
        "end": len(text),
        "text": text,
        "page": None,
    }


def bad_fact_value_type():
    d = valid_attribute_fact()
    d["value_type"] = "money"
    return d


def bad_fact_confidence():
    d = valid_attribute_fact()
    d["evidence"]["confidence"] = "high"
    return d


def bad_source_kind():
    d = valid_source()
    d["kind"] = "blob"
    return d


def bad_model_field_type():
    d = valid_model()
    del d["entity_types"][0]["fields"][0]["type"]
    return d


def bad_chunk_start():
    d = valid_chunk()
    d["start"] = "0"
    return d


CASES = [
    ("fact_value_type", "fact_from_dict", valid_attribute_fact, bad_fact_value_type, "value_type"),
    ("fact_confidence", "fact_from_dict", valid_attribute_fact, bad_fact_confidence, "confidence"),
    ("source_kind", "source_from_dict", valid_source, bad_source_kind, "kind"),
    ("model_field_type", "model_from_dict", valid_model, bad_model_field_type, "type"),
    ("chunk_start", "chunk_from_dict", valid_chunk, bad_chunk_start, "start"),
]


@pytest.mark.parametrize(
    "func_name, make_valid, make_bad, key",
    [(c[1], c[2], c[3], c[4]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_from_dict_raises_record_format_error_naming_key(func_name, make_valid, make_bad, key):
    func = getattr(fp_records, func_name)

    # Sanity: the untouched dict is valid and parses without error.
    func(copy.deepcopy(make_valid()))

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        func(make_bad())

    assert key in str(excinfo.value)


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)