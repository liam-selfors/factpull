# hotdocs-criterion: sha256:42911e43edaa5bf045f9cea1270993db352e7089269c47bac520ef67a30a1e7d
"""AC-REC-001: an attribute Fact round-trips through to_dict / fact_from_dict."""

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


def test_attribute_fact_round_trips_through_dict():
    f = make_fact()

    result = fp_records.fact_from_dict(fp_records.to_dict(f))

    assert result == f

    evidence = field(result, "evidence")
    assert isinstance(evidence, fp_records.Evidence)

    location = field(evidence, "location")
    assert isinstance(location, fp_records.Location)

    encoded = json.dumps(fp_records.to_dict(f))
    assert isinstance(encoded, str)


def test_round_trip_preserves_nested_values():
    f = make_fact()

    result = fp_records.fact_from_dict(fp_records.to_dict(f))

    assert field(result, "kind") == "attribute"
    assert field(result, "entity_type") == "person"
    assert field(result, "entity_name") == "Jane Doe"
    assert field(result, "attribute") == "job_title"
    assert field(result, "value") == "CFO"
    assert field(result, "value_type") == "string"

    evidence = field(result, "evidence")
    assert field(evidence, "source_id") == "sources/memo.md"
    assert field(evidence, "quote") == "Jane Doe as CFO"
    assert field(evidence, "confidence") == 0.9

    location = field(evidence, "location")
    assert field(location, "start") == 0
    assert field(location, "end") == 15
    assert field(location, "row") is None
    assert field(location, "column") is None
    assert field(location, "pointer") is None
    assert field(location, "page") is None