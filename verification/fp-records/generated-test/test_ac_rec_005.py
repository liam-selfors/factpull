# hotdocs-criterion: sha256:adc41b1a67c72fc8dab7122fdc4cdecb49b2eb37b107ad97bd584258d02e1231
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
            "end": 8,
            "page": None,
        },
        "quote": "Jane Doe",
        "confidence": 0.9,
    }


def _entity_fact_dict(kind):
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


def test_read_facts_rejects_out_of_set_kind_on_line_2(tmp_path):
    path = tmp_path / "facts.jsonl"
    line1 = json.dumps(_entity_fact_dict("entity"), ensure_ascii=False)
    line2 = json.dumps(_entity_fact_dict("opinion"), ensure_ascii=False)
    path.write_text(line1 + "\n" + line2 + "\n", encoding="utf-8")

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.read_facts(str(path))

    message = str(excinfo.value)
    assert "kind" in message
    assert "line 2" in message


def test_record_format_error_is_value_error():
    assert issubclass(fp_records.RecordFormatError, ValueError)


def test_source_from_dict_missing_content_hash_raises():
    full = _source_dict()
    # Sanity: the complete dict is accepted.
    fp_records.source_from_dict(dict(full))

    d = dict(full)
    del d["content_hash"]

    with pytest.raises(fp_records.RecordFormatError) as excinfo:
        fp_records.source_from_dict(d)

    assert "content_hash" in str(excinfo.value)