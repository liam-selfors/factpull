# hotdocs-criterion: sha256:5e558856db3d8fd644b5486dac62362ff9dde07960e47e2feed97fd688890d66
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


def _make_facts():
    entity = {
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
    }
    attribute = {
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
    }
    relationship = {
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
    }
    return [
        fp_records.fact_from_dict(entity),
        fp_records.fact_from_dict(attribute),
        fp_records.fact_from_dict(relationship),
    ]


def test_ac_rec_004_write_then_read_creates_parent_and_preserves_order(tmp_path):
    facts = _make_facts()
    out_dir = tmp_path / "out"
    assert not out_dir.exists()
    path = str(out_dir / "facts.jsonl")

    fp_records.write_facts(facts, path)

    assert os.path.isfile(path)
    with open(path, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    non_blank = [line for line in content.split("\n") if line.strip() != ""]
    assert len(non_blank) == 3

    result = fp_records.read_facts(path)

    assert len(result) == 3
    assert result == facts
    assert [field(f, "kind") for f in result] == ["entity", "attribute", "relationship"]
    assert [field(f, "entity_name") for f in result] == ["Acme Corp", "Jane Doe", "Jane Doe"]
    for got, want in zip(result, facts):
        assert fp_records.to_dict(got) == fp_records.to_dict(want)