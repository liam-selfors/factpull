# hotdocs-criterion: sha256:b61b569e134c652d635f6bd3c2cf928754911672b8e36dddfe21bb51e4e733dd
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(entity_name, attribute, value):
    location = fp_records.Location(start=0, end=len(value))
    evidence = fp_records.Evidence(
        source_id="sources/memo.md",
        location=location,
        quote=value,
        confidence=0.9,
    )
    return fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name=entity_name,
        attribute=attribute,
        value=value,
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=evidence,
    )


def test_write_facts_utf8_json_lines_in_order_unescaped(tmp_path):
    first = make_fact("Jane Doe", "job_title", "CFO")
    second = make_fact("Jane Doe", "city", "Zürich")
    facts = [first, second]
    path = tmp_path / "nested" / "dir" / "facts.jsonl"

    fp_records.write_facts(facts, str(path))

    data = path.read_bytes()
    expected = "".join(
        json.dumps(fp_records.to_dict(f), ensure_ascii=False) + "\n" for f in facts
    )
    assert data.decode("utf-8") == expected
    assert data == expected.encode("utf-8")
    text = data.decode("utf-8")
    assert "Zürich" in text
    assert "\\u00fc" not in text
    assert "Zürich".encode("utf-8") in data
    lines = text.split("\n")
    assert len(lines) == 3 and lines[2] == ""


def test_empty_list_writes_empty_file_and_reads_back_empty(tmp_path):
    path = tmp_path / "empty.jsonl"

    fp_records.write_facts([], str(path))

    assert path.read_bytes() == b""
    assert fp_records.read_facts(str(path)) == []


def test_read_facts_skips_blank_and_whitespace_lines(tmp_path):
    first = make_fact("Jane Doe", "job_title", "CFO")
    second = make_fact("John Roe", "city", "Zürich")
    line1 = json.dumps(fp_records.to_dict(first), ensure_ascii=False)
    line2 = json.dumps(fp_records.to_dict(second), ensure_ascii=False)
    content = line1 + "\n" + "   " + "\n" + "" + "\n" + line2 + "\n"
    path = tmp_path / "facts.jsonl"
    path.write_bytes(content.encode("utf-8"))

    result = fp_records.read_facts(str(path))

    assert len(result) == 2
    assert result == [first, second]
    assert field(result[0], "entity_name") == "Jane Doe"
    assert field(result[0], "value") == "CFO"
    assert field(result[1], "entity_name") == "John Roe"
    assert field(result[1], "value") == "Zürich"