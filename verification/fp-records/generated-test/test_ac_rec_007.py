# hotdocs-criterion: sha256:5f674eae1f3546ce71ebde862a62192743b8f1aa9af71f66eb2d1bff5e6f3593
"""AC-REC-007: fact_id hashes to_dict(f) without evidence.confidence and does not mutate f."""

import hashlib
import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fact():
    location = fp_records.Location(
        row=None,
        column=None,
        pointer=None,
        start=0,
        end=9,
        page=None,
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


def test_ac_rec_007_fact_id_excludes_confidence_and_does_not_mutate():
    f = _make_fact()

    result = fp_records.fact_id(f)

    d = fp_records.to_dict(f)
    del d["evidence"]["confidence"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    assert isinstance(result, str)
    assert result == expected
    assert len(result) == 16
    assert result == result.lower()

    after = fp_records.to_dict(f)
    assert field(field(after, "evidence"), "confidence") == 0.7
    assert field(field(f, "evidence"), "confidence") == 0.7


def test_ac_rec_007_fact_id_repeated_call_unchanged():
    f = _make_fact()
    before = fp_records.to_dict(f)

    first = fp_records.fact_id(f)
    second = fp_records.fact_id(f)

    assert first == second
    assert fp_records.to_dict(f) == before
    assert field(field(fp_records.to_dict(f), "evidence"), "confidence") == 0.7