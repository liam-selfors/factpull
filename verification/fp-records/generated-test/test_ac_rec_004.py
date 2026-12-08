# hotdocs-criterion: sha256:12bba6c16544d4f8208e5077cb50d87496e6f0841051e5c47452504f875dab3d
import os

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _text_location(start, end):
    return fp_records.Location(
        row=None, column=None, pointer=None, start=start, end=end, page=None
    )


def _make_facts():
    entity = fp_records.Fact(
        kind="entity",
        entity_type="company",
        entity_name="Acme Corp",
        attribute=None,
        value=None,
        value_type=None,
        target_type=None,
        target_name=None,
        relation=None,
        evidence=fp_records.Evidence(
            source_id="sources/memo.md",
            location=_text_location(0, 9),
            quote="Acme Corp",
            confidence=0.92,
        ),
    )
    attribute = fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name="Jane Doe",
        attribute="job_title",
        value="CFO",
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=fp_records.Evidence(
            source_id="sources/memo.md",
            location=_text_location(16, 31),
            quote="Jane Doe as CFO",
            confidence=0.9,
        ),
    )
    relationship = fp_records.Fact(
        kind="relationship",
        entity_type="person",
        entity_name="Jane Doe",
        attribute=None,
        value=None,
        value_type=None,
        target_type="company",
        target_name="Acme Corp",
        relation="employed_by",
        evidence=fp_records.Evidence(
            source_id="sources/customers.csv",
            location=fp_records.Location(
                row=3, column="employer", pointer=None, start=None, end=None, page=None
            ),
            quote="Acme Corp",
            confidence=1.0,
        ),
    )
    return [entity, attribute, relationship]


def test_ac_rec_004_write_then_read_round_trips_three_facts(tmp_path):
    facts = _make_facts()
    out_dir = tmp_path / "out"
    assert not out_dir.exists()
    path = str(out_dir / "facts.jsonl")

    fp_records.write_facts(facts, path)
    result = fp_records.read_facts(path)

    assert os.path.isfile(path)
    with open(path, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    non_blank = [line for line in content.split("\n") if line.strip()]
    assert len(non_blank) == 3

    assert len(result) == 3
    assert [field(r, "kind") for r in result] == ["entity", "attribute", "relationship"]
    for got, want in zip(result, facts):
        for name in (
            "kind",
            "entity_type",
            "entity_name",
            "attribute",
            "value",
            "value_type",
            "target_type",
            "target_name",
            "relation",
        ):
            assert field(got, name) == field(want, name)
        got_ev = field(got, "evidence")
        want_ev = field(want, "evidence")
        for name in ("source_id", "quote", "confidence"):
            assert field(got_ev, name) == field(want_ev, name)
        got_loc = field(got_ev, "location")
        want_loc = field(want_ev, "location")
        for name in ("row", "column", "pointer", "start", "end", "page"):
            assert field(got_loc, name) == field(want_loc, name)

    assert result == facts