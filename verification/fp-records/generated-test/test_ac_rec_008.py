# hotdocs-criterion: sha256:1adfaf659e5abfc44a8aad6513f84867cc8bdbe34b9a459589b1674eec1f2720
"""AC-REC-008: write_facts / read_facts JSON Lines format (R-REC-003)."""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence(quote, start, end):
    loc = fp_records.Location(
        row=None, column=None, pointer=None, start=start, end=end, page=None
    )
    return fp_records.Evidence(
        source_id="sources/memo.md",
        location=loc,
        quote=quote,
        confidence=0.9,
    )


def _two_facts():
    f1 = fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name="Jane Doe",
        attribute="job_title",
        value="CFO",
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=_evidence("Jane Doe as CFO", 0, 15),
    )
    f2 = fp_records.Fact(
        kind="attribute",
        entity_type="company",
        entity_name="Acme Corp",
        attribute="city",
        value="Zürich",
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=_evidence("Acme Corp of Zürich", 20, 39),
    )
    return [f1, f2]


def _line(fact):
    return json.dumps(fp_records.to_dict(fact), ensure_ascii=False) + "\n"


def test_write_facts_writes_utf8_json_lines_in_order_unescaped(tmp_path):
    facts = _two_facts()
    path = tmp_path / "nested" / "dir" / "facts.jsonl"

    fp_records.write_facts(facts, str(path))

    data = path.read_bytes()
    expected = (_line(facts[0]) + _line(facts[1])).encode("utf-8")
    assert data == expected

    text = data.decode("utf-8")
    lines = text.split("\n")
    assert len(lines) == 3 and lines[2] == ""
    assert lines[0] + "\n" == _line(facts[0])
    assert lines[1] + "\n" == _line(facts[1])

    assert "Zürich".encode("utf-8") in data
    assert b"\\u00fc" not in data
    assert b"\\u00FC" not in data
    assert b"\r" not in data


def test_write_empty_list_gives_empty_file_and_read_returns_empty(tmp_path):
    path = tmp_path / "empty" / "facts.jsonl"

    fp_records.write_facts([], str(path))

    assert path.read_bytes() == b""
    assert fp_records.read_facts(str(path)) == []


def test_read_facts_skips_blank_and_whitespace_lines(tmp_path):
    facts = _two_facts()
    path = tmp_path / "facts.jsonl"
    content = _line(facts[0]) + "   \n" + "\n" + _line(facts[1])
    path.write_bytes(content.encode("utf-8"))

    result = fp_records.read_facts(str(path))

    assert len(result) == 2
    assert result == facts
    assert field(result[0], "value") == "CFO"
    assert field(result[1], "value") == "Zürich"
    assert field(result[1], "entity_name") == "Acme Corp"