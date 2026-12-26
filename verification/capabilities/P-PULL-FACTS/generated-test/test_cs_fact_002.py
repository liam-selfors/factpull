# hotdocs-criterion: sha256:eccbf2cd49d4d700bbe995b190f388c73ebfd708b0cf8414b1b3197bcb2941da
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and is not kept among the facts."""

import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.md"

GOOD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Acme Corp",
    "quote": "Acme Corp",
    "confidence": 0.95,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Globex Industries",
    "quote": "Globex Industries signed the deal",
    "confidence": 0.95,
}


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        min_confidence=0.5,
        repo_root=str(tmp_path),
    )

    # The stub model was actually consulted.
    assert log_path.is_file()
    calls = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The fact whose span is missing is not among the kept facts.
    kept_names = [field(f, "entity_name") for f in facts]
    kept_quotes = [field(field(f, "evidence"), "quote") for f in facts]
    assert "Globex Industries" not in kept_names
    assert BAD_ITEM["quote"] not in kept_quotes

    # The good fact is kept (sanity check that extraction works at all).
    assert "Acme Corp" in kept_names

    # The report lists the bad fact as rejected with reason span_not_found.
    matching = [
        r for r in rejected
        if field(r, "reason") == "span_not_found"
        and field(field(r, "item"), "quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rej = matching[0]
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    assert dict(field(rej, "item")) == BAD_ITEM

    # The good fact is not reported as rejected.
    for r in rejected:
        assert field(field(r, "item"), "quote") != GOOD_ITEM["quote"]