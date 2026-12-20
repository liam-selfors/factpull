# hotdocs-criterion: sha256:ecd89fa1359dbcda65d78a9800ddbc9ce97dddd98a14b94c07727f7898009a47
"""AC-REC-007: fact_id hashes to_dict(f) minus evidence.confidence, without mutating f."""

import copy
import hashlib
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fact():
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


def test_fact_id_hashes_dict_without_confidence_and_does_not_mutate():
    f = _make_fact()
    before = copy.deepcopy(f)

    result = fp_records.fact_id(f)

    # f and everything reachable from it is unchanged
    assert f == before
    assert field(field(f, "evidence"), "confidence") == 0.7

    # to_dict(f) still carries the confidence afterwards
    after = fp_records.to_dict(f)
    assert after["evidence"]["confidence"] == 0.7

    # Expected id computed from a fresh to_dict with confidence removed
    d = fp_records.to_dict(f)
    del d["evidence"]["confidence"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    assert isinstance(result, str)
    assert len(result) == 16
    assert result == result.lower()
    assert all(c in "0123456789abcdef" for c in result)
    assert result == expected

    # Still unchanged after the expected-value computation too
    assert fp_records.to_dict(f)["evidence"]["confidence"] == 0.7