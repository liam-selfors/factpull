# hotdocs-criterion: sha256:75a467120fe5d449b68fff3717651faac66291c04129f4f5b92e7a340b5842c2
import os

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence(quote, start, end, confidence):
    return {
        "source_id": "sources/memo.md",
        "location": {
            "row": None,
            "column": None,
            "pointer": None,
            "start": start,
            "end": end,
            "page": None,
        },
        "quote": quote,
        "confidence": confidence,
    }


def _make_facts():
    d1 = {
        "kind": "entity",
        "entity_type": "company",
        "entity_name": "Acme Corp",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence("Acme Corp", 0, 9, 0.92),
    }
    d2 = {
        "kind": "attribute",
        "entity_type": "person",
        "entity_name": "Jane Doe",
        "attribute": "job_title",
        "value": "CFO",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence("Jane Doe as CFO", 16, 31, 0.9),
    }
    d3 = {
        "kind": "relationship",
        "entity_type": "person",
        "entity_name": "Jane Doe",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "company",
        "target_name": "Acme Corp",
        "relation": "works_for",
        "evidence": _evidence("Acme Corp hired Jane Doe", 0, 24, 0.75),
    }
    return [fp_records.fact_from_dict(d) for d in (d1, d2, d3)]


def test_ac_rec_004_write_creates_parents_and_read_preserves_order(tmp_path):
    facts = _make_facts()
    out_dir = tmp_path / "out"
    assert not out_dir.exists()
    path = str(out_dir / "facts.jsonl")

    fp_records.write_facts(facts, path)
    assert os.path.isfile(path)

    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8")
    non_blank = [line for line in text.split("\n") if line.strip() != ""]
    assert len(non_blank) == 3

    result = fp_records.read_facts(path)
    assert isinstance(result, list)
    assert len(result) == 3
    assert result == facts

    expected_names = [
        ("entity", "Acme Corp"),
        ("attribute", "Jane Doe"),
        ("relationship", "Jane Doe"),
    ]
    got_names = [
        (field(f, "kind"), field(f, "entity_name")) for f in result
    ]
    assert got_names == expected_names
    assert field(result[1], "value") == "CFO"
    assert field(result[2], "relation") == "works_for"