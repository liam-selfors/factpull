# hotdocs-criterion: sha256:9f48061bfbd3db73f2c2645bb2c28a9795a2ceea24bfa2642151b5ec5dc39e6a
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_location(start, end):
    return fp_records.Location(
        row=None,
        column=None,
        pointer=None,
        start=start,
        end=end,
        page=None,
    )


def make_evidence(quote, start, end, confidence):
    return fp_records.Evidence(
        source_id="sources/memo.md",
        location=make_location(start, end),
        quote=quote,
        confidence=confidence,
    )


def make_facts():
    first = fp_records.Fact(
        kind="entity",
        entity_type="person",
        entity_name="Jane Doe",
        attribute=None,
        value=None,
        value_type=None,
        target_type=None,
        target_name=None,
        relation=None,
        evidence=make_evidence("Jane Doe", 0, 8, 0.9),
    )
    second = fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name="Jane Doe",
        attribute="city",
        value="Zürich",
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=make_evidence("Jane Doe lives in Zürich", 10, 34, 0.8),
    )
    return [first, second]


def expected_line(fact):
    return json.dumps(fp_records.to_dict(fact), ensure_ascii=False) + "\n"


def test_write_facts_writes_json_lines_in_order_with_unescaped_utf8(tmp_path):
    facts = make_facts()
    path = tmp_path / "facts.jsonl"

    fp_records.write_facts(facts, str(path))

    data = path.read_bytes()
    expected = (expected_line(facts[0]) + expected_line(facts[1])).encode("utf-8")
    assert data == expected

    text = data.decode("utf-8")
    lines = text.split("\n")
    assert len(lines) == 3
    assert lines[2] == ""
    assert "Zürich" in lines[1]
    assert "Zürich".encode("utf-8") in data
    assert b"\\u00fc" not in data
    assert b"\\u00FC" not in data


def test_write_empty_list_writes_empty_file_and_reads_back_empty(tmp_path):
    path = tmp_path / "empty.jsonl"

    fp_records.write_facts([], str(path))

    assert path.exists()
    assert path.read_bytes() == b""
    assert fp_records.read_facts(str(path)) == []


def test_read_facts_skips_blank_and_whitespace_only_lines(tmp_path):
    facts = make_facts()
    path = tmp_path / "facts.jsonl"
    content = (
        expected_line(facts[0])
        + "   \n"
        + "\n"
        + expected_line(facts[1])
    )
    path.write_bytes(content.encode("utf-8"))

    result = fp_records.read_facts(str(path))

    assert len(result) == 2
    assert fp_records.to_dict(result[0]) == fp_records.to_dict(facts[0])
    assert fp_records.to_dict(result[1]) == fp_records.to_dict(facts[1])
    assert field(result[0], "kind") == "entity"
    assert field(result[1], "value") == "Zürich"