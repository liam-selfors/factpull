# hotdocs-criterion: sha256:03af7076997d2d81f3cf3936434adec1bb07881c2e4a1c582e3476022f93e4d7
"""AC-REC-004: write_facts creates parent dirs; read_facts round-trips in order."""

import os

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _location(start, end):
    return {
        "row": None,
        "column": None,
        "pointer": None,
        "start": start,
        "end": end,
        "page": None,
    }


def _evidence(quote, start, confidence):
    return {
        "source_id": "sources/memo.md",
        "location": _location(start, start + len(quote)),
        "quote": quote,
        "confidence": confidence,
    }


def _fact_dicts():
    return [
        {
            "kind": "entity",
            "entity_type": "company",
            "entity_name": "Acme Corp",
            "attribute": None,
            "value": None,
            "value_type": None,
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": _evidence("Acme Corp", 0, 0.92),
        },
        {
            "kind": "attribute",
            "entity_type": "person",
            "entity_name": "Jane Doe",
            "attribute": "job_title",
            "value": "CFO",
            "value_type": "string",
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": _evidence("Jane Doe as CFO", 16, 0.9),
        },
        {
            "kind": "relationship",
            "entity_type": "person",
            "entity_name": "Jane Doe",
            "attribute": None,
            "value": None,
            "value_type": None,
            "target_type": "company",
            "target_name": "Acme Corp",
            "relation": "employed_by",
            "evidence": _evidence("Acme Corp hired Jane Doe", 0, 0.8),
        },
    ]


def test_write_then_read_three_facts_creates_dir_and_preserves_order(tmp_path):
    facts = [fp_records.fact_from_dict(d) for d in _fact_dicts()]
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
    assert len(result) == 3

    expected_names = ["Acme Corp", "Jane Doe", "Jane Doe"]
    expected_kinds = ["entity", "attribute", "relationship"]
    for got, want, kind, name in zip(result, facts, expected_kinds, expected_names):
        assert field(got, "kind") == kind
        assert field(got, "entity_name") == name
        assert fp_records.to_dict(got) == fp_records.to_dict(want)
        assert got == want

    assert field(result[1], "value") == "CFO"
    assert field(result[2], "relation") == "employed_by"