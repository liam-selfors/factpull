# hotdocs-criterion: sha256:121748429f944555b47f29475b4828ed1ce93ed2f07528c47e888b3c86492c22
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and is not kept among the facts."""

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
    "confidence": 0.9,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Globex Industries",
    "quote": "Globex Industries signed the contract",
    "confidence": 0.9,
}


def test_fact_with_quote_not_in_chunk_is_rejected_span_not_found(tmp_path):
    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )
    assert BAD_ITEM["quote"] not in TEXT

    calls = []

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        calls.append((system, prompt, schema, model, cache_dir))
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        min_confidence=0.5,
        repo_root=str(tmp_path),
    )

    assert len(calls) == 1

    facts = field(result, "facts")
    rejected = field(result, "rejected")

    # The fact whose span is missing is not among the kept facts.
    names = [field(f, "entity_name") for f in facts]
    assert "Globex Industries" not in names
    for f in facts:
        ev = field(f, "evidence")
        assert field(ev, "quote") != BAD_ITEM["quote"]

    # The good fact is still kept, so the stub was read.
    assert "Acme Corp" in names

    # The report lists it as rejected with reason span_not_found.
    span_rejections = [r for r in rejected if field(r, "reason") == "span_not_found"]
    assert len(span_rejections) == 1
    rej = span_rejections[0]
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    item = field(rej, "item")
    assert item["quote"] == BAD_ITEM["quote"]
    assert item["entity_name"] == BAD_ITEM["entity_name"]

    # The good fact was not rejected.
    for r in rejected:
        assert field(r, "item")["quote"] != GOOD_ITEM["quote"]