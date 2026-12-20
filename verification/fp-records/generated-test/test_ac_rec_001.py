# hotdocs-criterion: sha256:da0e6c8e403e2a930dae2e1ad582c4b18150dcae0ac63de8064189222e6fe5b9
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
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
    f = make_fact()

    d = fp_records.to_dict(f)
    result = fp_records.fact_from_dict(d)

    # The result equals the original fact.
    assert result == f

    # Its evidence is an Evidence instance, and its location a Location instance.
    evidence = field(result, "evidence")
    assert isinstance(evidence, fp_records.Evidence)
    location = field(evidence, "location")
    assert isinstance(location, fp_records.Location)

    # Nested values survived the round trip.
    assert field(result, "kind") == "attribute"
    assert field(result, "entity_type") == "person"
    assert field(result, "entity_name") == "Jane Doe"
    assert field(result, "attribute") == "job_title"
    assert field(result, "value") == "CFO"
    assert field(result, "value_type") == "string"
    assert field(evidence, "source_id") == "sources/memo.md"
    assert field(evidence, "quote") == "Jane Doe as CFO"
    assert field(evidence, "confidence") == 0.9
    assert field(location, "start") == 0
    assert field(location, "end") == 15

    # to_dict(f) is JSON-serialisable.
    text = json.dumps(fp_records.to_dict(f))
    assert isinstance(text, str)
    assert json.loads(text) == fp_records.to_dict(f)