# hotdocs-criterion: sha256:3df5aee3c91111b9b38322c999aebe142ef7d24f05f94da14eb2e02522fcd351
"""AC-REC-001: a Fact round-trips through to_dict / fact_from_dict.

Given a Fact of kind "attribute" for entity "Jane Doe" of type "person",
  attribute "job_title", value "CFO", value_type "string", with Evidence
  for source "sources/memo.md" at Location start 0, end 15, quote
  "Jane Doe as CFO", confidence 0.9
When fact_from_dict(to_dict(f)) is called
Then the result equals f, its evidence is an Evidence instance, its
  location is a Location instance, and json.dumps(to_dict(f)) succeeds
"""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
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
        target_type=None,
        target_name=None,
        relation=None,
        evidence=evidence,
    )


def test_fact_round_trips_through_to_dict_and_fact_from_dict():
    f = make_fact()

    d = fp_records.to_dict(f)
    result = fp_records.fact_from_dict(d)

    # The result equals f.
    assert result == f

    # Its evidence is an Evidence instance.
    evidence = field(result, "evidence")
    assert isinstance(evidence, fp_records.Evidence)

    # Its location is a Location instance.
    location = field(evidence, "location")
    assert isinstance(location, fp_records.Location)

    # json.dumps(to_dict(f)) succeeds.
    text = json.dumps(fp_records.to_dict(f))
    assert isinstance(text, str)
    assert json.loads(text) == fp_records.to_dict(f)


def test_round_trip_does_not_mutate_original():
    f = make_fact()
    original = make_fact()

    fp_records.fact_from_dict(fp_records.to_dict(f))

    assert f == original