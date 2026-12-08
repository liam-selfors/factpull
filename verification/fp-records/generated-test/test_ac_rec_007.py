# hotdocs-criterion: sha256:f253cdcb25f7212c77296dd0add3a7d6f5100fc36de47b2f1c50e864bc0f73d0
import hashlib
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
    location = fp_records.Location(start=0, end=9)
    evidence = fp_records.Evidence(
        source_id="sources/memo.md",
        location=location,
        quote="Acme Corp",
        confidence=0.7,
    )
    return fp_records.Fact(
        kind="entity",
        entity_type="company",
        entity_name="Acme Corp",
        evidence=evidence,
    )


def test_ac_rec_007_fact_id_hashes_dict_without_confidence():
    f = make_fact()

    result = fp_records.fact_id(f)

    d = fp_records.to_dict(f)
    del d["evidence"]["confidence"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    assert isinstance(result, str)
    assert len(result) == 16
    assert result == result.lower()
    assert all(c in "0123456789abcdef" for c in result)
    assert result == expected

    # fact_id must not have modified f or anything reachable from it.
    after = fp_records.to_dict(f)
    assert after["evidence"]["confidence"] == 0.7
    assert field(field(f, "evidence"), "confidence") == 0.7


def test_ac_rec_007_fact_id_ignores_confidence():
    f = make_fact()
    g = make_fact()
    g.evidence.confidence = 0.2

    assert fp_records.fact_id(f) == fp_records.fact_id(g)
    assert field(field(f, "evidence"), "confidence") == 0.7
    assert field(field(g, "evidence"), "confidence") == 0.2