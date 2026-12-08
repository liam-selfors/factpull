# hotdocs-criterion: sha256:e7156ad9ac73bb6570a07b41e181ff5f783cdc31eda51458885e8630aa3f017f
"""AC-REC-001: an attribute Fact round-trips through to_dict / fact_from_dict.

Covers: R-REC-001
"""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fact():
    location = fp_records.Location(start=0, end=15)
    evidence = fp_records.Evidence(
        source_id="sources/memo.md",
        location=location,
        quote="Jane Doe as CFO",
        confidence=0.9,
    )
    return fp_records.Fact(
        kind="attribute",
        entity_type="person",
        entity_name="Jane Doe",
        attribute="job_title",
        value="CFO",
        value_type="string",
        evidence=evidence,
    )


def test_ac_rec_001_attribute_fact_round_trips():
    f = _make_fact()

    d = fp_records.to_dict(f)
    result = fp_records.fact_from_dict(d)

    # The result equals the original fact.
    assert result == f

    # Its evidence is rebuilt as an Evidence instance.
    evidence = field(result, "evidence")
    assert isinstance(evidence, fp_records.Evidence)

    # Its location is rebuilt as a Location instance.
    location = field(evidence, "location")
    assert isinstance(location, fp_records.Location)

    # json.dumps(to_dict(f)) succeeds.
    text = json.dumps(fp_records.to_dict(f))
    assert isinstance(text, str)
    assert json.loads(text) == fp_records.to_dict(f)


def test_ac_rec_001_round_trip_does_not_alias_input():
    f = _make_fact()
    result = fp_records.fact_from_dict(fp_records.to_dict(f))

    assert result == f
    assert isinstance(field(result, "evidence"), fp_records.Evidence)
    assert isinstance(
        field(field(result, "evidence"), "location"), fp_records.Location
    )
    # Plain JSON types throughout the dict form.
    json.dumps(fp_records.to_dict(result))