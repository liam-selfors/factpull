# hotdocs-criterion: sha256:3b11ffd7a830bced47b4b6b5f7f1424906b4a4f137c01c9f563afe2285273777
import copy
import hashlib
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
    location = fp_records.Location(
        row=None, column=None, pointer=None, start=0, end=9, page=None
    )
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
        attribute=None,
        value=None,
        value_type=None,
        target_type=None,
        target_name=None,
        relation=None,
        evidence=evidence,
    )


def test_ac_rec_007_fact_id_hashes_to_dict_without_confidence():
    f = make_fact()

    d = copy.deepcopy(fp_records.to_dict(f))
    assert d["evidence"]["confidence"] == 0.7
    del d["evidence"]["confidence"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    result = fp_records.fact_id(f)

    assert isinstance(result, str)
    assert len(result) == 16
    assert result == result.lower()
    assert all(c in "0123456789abcdef" for c in result)
    assert result == expected

    # fact_id must not have modified f or anything reachable from it
    after = fp_records.to_dict(f)
    assert after["evidence"]["confidence"] == 0.7
    assert field(field(f, "evidence"), "confidence") == 0.7

    # Calling again yields the same id and still leaves confidence intact
    assert fp_records.fact_id(f) == expected
    assert fp_records.to_dict(f)["evidence"]["confidence"] == 0.7