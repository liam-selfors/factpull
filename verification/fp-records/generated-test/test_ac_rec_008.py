# hotdocs-criterion: sha256:6613f1a707357b727e45e5b0c26f5f1dcb6b004cdaf18b20c7ece41606551878
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_location(start, end):
    return fp_records.Location(
        row=None, column=None, pointer=None, start=start, end=end, page=None
    )


def make_evidence(quote, start, end, confidence):
    return fp_records.Evidence(
        source_id="sources/memo.md",
        location=make_location(start, end),
        quote=quote,
        confidence=confidence,
    )


def make_entity_fact():
    return fp_records.Fact(
        kind="entity",
        entity_type="company",
        entity_name="Acme Corp",
        attribute=None,
        value=None,
        value_type=None,
        target_type=None,
        target_name=None,
        relation=None,
        evidence=make_evidence("Acme Corp", 0, 9, 0.92),
    )


def make_zurich_fact():
    return fp_records.Fact(
        kind="attribute",
        entity_type="company",
        entity_name="Acme Corp",
        attribute="city",
        value="Zürich",
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=make_evidence("based in Zürich", 20, 35, 0.9),
    )


def expected_line(fact):
    return json.dumps(fp_records.to_dict(fact), ensure_ascii=False) + "\n"


def test_write_facts_two_facts_utf8_lines_in_order_unescaped(tmp_path):
    f1 = make_entity_fact()
    f2 = make_zurich_fact()
    facts = [f1, f2]
    path = tmp_path / "nested" / "dir" / "facts.jsonl"

    result = fp_records.write_facts(facts, str(path))
    assert result is None

    assert path.is_file()
    data = path.read_bytes()
    expected = expected_line(f1) + expected_line(f2)
    assert data == expected.encode("utf-8")
    assert data.decode("utf-8") == expected
    assert "Zürich".encode("utf-8") in data
    assert b"\\u00fc" not in data
    assert b"\\u00FC" not in data
    assert b"\r" not in data
    assert data.endswith(b"\n")
    assert data.count(b"\n") == 2


def test_write_and_read_empty_list(tmp_path):
    path = tmp_path / "empty" / "facts.jsonl"

    fp_records.write_facts([], str(path))

    assert path.is_file()
    assert path.read_bytes() == b""

    got = fp_records.read_facts(str(path))
    assert list(got) == []


def test_read_facts_skips_blank_and_whitespace_only_lines(tmp_path):
    f1 = make_entity_fact()
    f2 = make_zurich_fact()
    line1 = json.dumps(fp_records.to_dict(f1), ensure_ascii=False)
    line2 = json.dumps(fp_records.to_dict(f2), ensure_ascii=False)
    content = line1 + "\n" + "   " + "\n" + "" + "\n" + line2 + "\n"
    path = tmp_path / "facts.jsonl"
    path.write_bytes(content.encode("utf-8"))

    got = fp_records.read_facts(str(path))

    got = list(got)
    assert len(got) == 2
    assert fp_records.to_dict(got[0]) == fp_records.to_dict(f1)
    assert fp_records.to_dict(got[1]) == fp_records.to_dict(f2)
    assert field(got[0], "kind") == "entity"
    assert field(got[1], "value") == "Zürich"
    assert got[0] == f1
    assert got[1] == f2