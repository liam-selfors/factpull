# hotdocs-criterion: sha256:bbdd27bf87a229b9de9eef11936c64ec831f863741dc69bc7bfd99f3f8a2e37f
"""AC-REC-008: write_facts writes UTF-8 JSON Lines in order, unescaped;
an empty list round-trips to an empty file; read_facts skips blank lines."""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_dicts():
    first = {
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
    second = {
        "kind": "attribute",
        "entity_type": "company",
        "entity_name": "Acme Corp",
        "attribute": "city",
        "value": "Zürich",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "sources/customers.csv",
            "location": {
                "row": 2,
                "column": "city",
                "pointer": None,
                "start": None,
                "end": None,
                "page": None,
            },
            "quote": "Zürich",
            "confidence": 1.0,
        },
    }
    return [first, second]


def _facts():
    return [fp_records.fact_from_dict(d) for d in _fact_dicts()]


def _line(fact):
    return json.dumps(fp_records.to_dict(fact), ensure_ascii=False) + "\n"


def test_write_facts_writes_utf8_json_lines_in_order_unescaped(tmp_path):
    facts = _facts()
    path = tmp_path / "nested" / "dir" / "facts.jsonl"

    fp_records.write_facts(facts, str(path))

    data = path.read_bytes()
    expected = (_line(facts[0]) + _line(facts[1])).encode("utf-8")
    assert data == expected

    text = data.decode("utf-8")
    lines = text.split("\n")
    assert len(lines) == 3 and lines[2] == ""
    assert "Zürich" in lines[1]
    assert "Zürich".encode("utf-8") in data
    assert b"\\u00fc" not in data
    assert "Zürich" not in lines[0]


def test_empty_list_writes_empty_file_and_reads_back_empty(tmp_path):
    path = tmp_path / "empty.jsonl"

    fp_records.write_facts([], str(path))

    assert path.read_bytes() == b""
    assert fp_records.read_facts(str(path)) == []


def test_read_facts_skips_blank_and_whitespace_only_lines(tmp_path):
    facts = _facts()
    path = tmp_path / "facts.jsonl"
    content = _line(facts[0]) + "   \n" + "\n" + _line(facts[1])
    path.write_bytes(content.encode("utf-8"))

    result = fp_records.read_facts(str(path))

    assert len(result) == 2
    assert fp_records.to_dict(result[0]) == fp_records.to_dict(facts[0])
    assert fp_records.to_dict(result[1]) == fp_records.to_dict(facts[1])
    assert field(result[0], "entity_name") == "Jane Doe"
    assert field(result[1], "value") == "Zürich"
    assert result == facts