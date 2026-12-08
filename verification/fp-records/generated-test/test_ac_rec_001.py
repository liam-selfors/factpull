# hotdocs-criterion: sha256:58cdce3bde36255f0e8c7c4aaa5b67635121ad4d52a3ac5b91fe8d04040f95c2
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


def test_ac_rec_001_fact_round_trip():
    f = make_fact()

    d = fp_records.to_dict(f)
    assert isinstance(d, dict)

    result = fp_records.fact_from_dict(fp_records.to_dict(f))

    assert result == f

    evidence = field(result, "evidence")
    assert isinstance(evidence, fp_records.Evidence)

    location = field(evidence, "location")
    assert isinstance(location, fp_records.Location)

    encoded = json.dumps(fp_records.to_dict(f))
    assert isinstance(encoded, str)
    assert json.loads(encoded) == fp_records.to_dict(f)