# hotdocs-criterion: sha256:ffc3f23e4d0ce647745a52d7fa2a1fcfe36f243aecb2e14852b0de81e245e743
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
            "evidence": {
                "source_id": "sources/memo.md",
                "location": {"row": None, "column": None, "pointer": None,
                             "start": 0, "end": 9, "page": None},
                "quote": "Acme Corp",
                "confidence": 0.92,
            },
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
            "evidence": {
                "source_id": "sources/memo.md",
                "location": {"row": None, "column": None, "pointer": None,
                             "start": 16, "end": 31, "page": 2},
                "quote": "Jane Doe as CFO",
                "confidence": 0.9,
            },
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
            "evidence": {
                "source_id": "sources/people.csv",
                "location": {"row": 3, "column": "employer", "pointer": None,
                             "start": None, "end": None, "page": None},
                "quote": "Acme Corp",
                "confidence": 1.0,
            },
        },
    ]


def test_ac_rec_004_write_then_read_creates_parent_and_preserves_order(tmp_path):
    facts = [fp_records.fact_from_dict(d) for d in _fact_dicts()]
    out_dir = tmp_path / "out"
    assert not out_dir.exists()
    path = out_dir / "facts.jsonl"

    fp_records.write_facts(facts, str(path))

    assert path.is_file()
    text = path.read_bytes().decode("utf-8")
    non_blank = [line for line in text.split("\n") if line.strip() != ""]
    assert len(non_blank) == 3

    result = fp_records.read_facts(str(path))
    assert len(result) == 3

    expected_names = [("entity", "Acme Corp"), ("attribute", "Jane Doe"),
                      ("relationship", "Jane Doe")]
    for got, original, (kind, name) in zip(result, facts, expected_names):
        assert field(got, "kind") == kind
        assert field(got, "entity_name") == name
        assert fp_records.to_dict(got) == fp_records.to_dict(original)
        assert got == original