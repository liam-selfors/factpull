# hotdocs-criterion: sha256:94719b0c3239dbf5a8262374650ce18de40ab98c99137cab5dd6ea29c11babc0
"""AC-REC-005: read_facts and source_from_dict raise RecordFormatError naming the bad key."""

import json

import pytest

import fp_records


def _valid_fact_dict():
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
        "evidence": {
            "source_id": "sources/memo.md",
            "location": {
                "row": None,
                "column": None,
                "pointer": None,
                "start": 0,
                "end": 15,
                "page": None,
            },
            "quote": "Jane Doe as CFO",
            "confidence": 0.9,
        },
    }


def _valid_source_dict():
    return {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "media_type": "text/csv",
        "meta": {},
    }


def test_read_facts_rejects_opinion_kind_on_line_2(tmp_path):
    first = _valid_fact_dict()
    second = _valid_fact_dict()
    second["kind"] = "opinion"

    path = tmp_path / "facts.jsonl"
    content = (
        json.dumps(first, ensure_ascii=False)
        + "\n"
        + json.dumps(second, ensure_ascii=False)
        + "\n"
    )
    path.write_text(content, encoding="utf-8")

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.read_facts(str(path))

    message = str(excinfo.value)
    assert "kind" in message
    assert "line 2" in message


def test_source_from_dict_rejects_missing_content_hash():
    d = _valid_source_dict()
    del d["content_hash"]

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)

    assert "content_hash" in str(excinfo.value)


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)