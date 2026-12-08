# hotdocs-criterion: sha256:ef7680741550fdff0a6c22566be802796395fd8868dc6ebdef3585ef4f25cd72
import re

import fp_records


HEX16 = re.compile(r"^[0-9a-f]{16}$")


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


def test_fact_id_ignores_confidence_and_distinguishes_value():
    low = make_fact("CFO", 0.4)
    high = make_fact("CFO", 0.9)
    other = make_fact("CEO", 0.4)

    id_low = fp_records.fact_id(low)
    id_high = fp_records.fact_id(high)
    id_other = fp_records.fact_id(other)

    assert id_low == id_high
    assert id_other != id_low
    assert id_other != id_high

    for value in (id_low, id_high, id_other):
        assert isinstance(value, str)
        assert len(value) == 16
        assert HEX16.match(value), value