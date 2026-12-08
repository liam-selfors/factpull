# hotdocs-criterion: sha256:b5ea763c4f51e4404e76644829259c022b2c790853cdcecf17b1f55382aad884
import re

import fp_records


def make_fact(value, confidence):
    location = fp_records.Location(
        row=None, column=None, pointer=None, start=0, end=15, page=None
    )
    evidence = fp_records.Evidence(
        source_id="sources/memo.md",
        location=location,
        quote="Jane Doe as CFO",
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


HEX16 = re.compile(r"\A[0-9a-f]{16}\Z")


def test_ac_rec_003_fact_id_ignores_confidence_and_depends_on_value():
    first = make_fact("CFO", 0.4)
    second = make_fact("CFO", 0.9)
    third = make_fact("CEO", 0.4)

    id_first = fp_records.fact_id(first)
    id_second = fp_records.fact_id(second)
    id_third = fp_records.fact_id(third)

    assert id_first == id_second
    assert id_third != id_first
    assert id_third != id_second

    for value in (id_first, id_second, id_third):
        assert isinstance(value, str)
        assert HEX16.match(value), value