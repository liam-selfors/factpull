# hotdocs-criterion: sha256:662fa1b5f7b5570376648829b4ca7557b5ba275c33fc97b9835ba1387e2fec71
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


def test_fact_id_is_sha256_prefix_of_dict_without_confidence():
    f = make_fact()

    # Build d from a deep copy so computing the expectation cannot affect f.
    d = copy.deepcopy(fp_records.to_dict(f))
    ev = field(d, "evidence")
    assert isinstance(ev, dict)
    assert ev["confidence"] == 0.7
    del ev["confidence"]

    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    result = fp_records.fact_id(f)

    assert isinstance(result, str)
    assert len(result) == 16
    assert result == result.lower()
    assert all(c in "0123456789abcdef" for c in result)
    assert result == expected

    # fact_id must not have mutated the fact's confidence.
    after = fp_records.to_dict(f)
    assert field(field(after, "evidence"), "confidence") == 0.7
    assert field(field(f, "evidence"), "confidence") == 0.7


def test_fact_id_called_twice_leaves_confidence_and_is_stable():
    f = make_fact()
    first = fp_records.fact_id(f)
    second = fp_records.fact_id(f)
    assert first == second
    assert fp_records.to_dict(f)["evidence"]["confidence"] == 0.7