# hotdocs-criterion: sha256:35c16156703fd9effd7e5ade2ccb6b166283ad643a1c65c0611ee46d8df04a59
"""AC-REC-003: fact_id ignores confidence but depends on value; ids are 16 lowercase hex chars."""

import re

import fp_records


def make_fact(value, confidence):
    location = fp_records.Location(
        row=None,
        column=None,
        pointer=None,
        start=0,
        end=15,
        page=None,
    )
    evidence = fp_records.Evidence(
        source_id="sources/memo.md",
        location=location,
        quote="Jane Doe as " + value,
        confidence=confidence,
    )
    return fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name="Jane Doe",
        attribute="job_title",
        value=value,
        value_type="string",
        target_type=None,
        target_name=None,
        relation=None,
        evidence=evidence,
    )


def test_ac_rec_003_fact_id_ignores_confidence_and_depends_on_value():
    low = make_fact("CFO", 0.4)
    high = make_fact("CFO", 0.9)
    # The third fact differs only in value from the first.
    other = make_fact("CFO", 0.4)
    other.value = "CEO"

    id_low = fp_records.fact_id(low)
    id_high = fp_records.fact_id(high)
    id_other = fp_records.fact_id(other)

    assert id_low == id_high
    assert id_other != id_low
    assert id_other != id_high

    hex16 = re.compile(r"[0-9a-f]{16}")
    for fid in (id_low, id_high, id_other):
        assert isinstance(fid, str)
        assert hex16.fullmatch(fid) is not None, fid