# hotdocs-criterion: sha256:465ae18bf49c079405271524c449b32770446e4f35f8701161074a0a3607e686
import json

import pytest

import fp_records


def _evidence_dict():
    return {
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
    }


def _entity_fact_dict():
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
        "evidence": _evidence_dict(),
    }


def _source_dict():
    return {
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": "/work/acme/sources/customers.csv",
        "content_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        "media_type": "text/csv",
        "meta": {},
    }


def test_read_facts_rejects_bad_kind_on_line_2(tmp_path):
    good = _entity_fact_dict()
    bad = _entity_fact_dict()
    bad["kind"] = "opinion"
    path = tmp_path / "facts.jsonl"
    content = (
        json.dumps(good, ensure_ascii=False)
        + "\n"
        + json.dumps(bad, ensure_ascii=False)
        + "\n"
    )
    path.write_text(content, encoding="utf-8")

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.read_facts(str(path))

    message = str(excinfo.value)
    assert "kind" in message
    assert "line 2" in message


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)


def test_source_from_dict_missing_content_hash():
    d = _source_dict()
    del d["content_hash"]

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)

    assert "content_hash" in str(excinfo.value)