# hotdocs-criterion: sha256:8f30f3c20905d278dbd6f503cafb6517c6f5fe9b217f238d22d7f8caaa5c8d93
import json

import pytest

import fp_records


def _valid_fact_dict(kind="attribute"):
    return {
        "kind": kind,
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


def test_read_facts_rejects_out_of_set_kind_on_line_2(tmp_path):
    path = tmp_path / "facts.jsonl"
    line1 = json.dumps(_valid_fact_dict("attribute"), ensure_ascii=False)
    line2 = json.dumps(_valid_fact_dict("opinion"), ensure_ascii=False)
    path.write_text(line1 + "\n" + line2 + "\n", encoding="utf-8")

    assert issubclass(fp_records.RecordFormatError, ValueError)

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