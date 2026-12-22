# hotdocs-criterion: sha256:6f1a7f360385c2d27ee7cd8ff105a48b283c5f5f481d62d910cc2af3c024fcdf
import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "sources/memo.md"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."

GOOD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Acme Corp",
    "quote": "Acme Corp",
    "confidence": 0.9,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "person",
    "entity_name": "John Smith",
    "quote": "John Smith signed the deal",
    "confidence": 0.95,
}


def make_stub(log_path):
    def call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"prompt": prompt, "model": model}) + "\n")
        return {"facts": [dict(BAD_ITEM), dict(GOOD_ITEM)]}

    return call


def test_fact_with_quoted_span_not_in_chunk_is_rejected_span_not_found(tmp_path):
    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )
    log_path = tmp_path / "calls.log"

    result = fact_extractor.extract(
        [chunk], model="stub-model", call=make_stub(str(log_path)), cache_dir=None
    )

    # The stub model was consulted exactly once, for the one chunk.
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0])["prompt"] == "Source: " + SOURCE_ID + "\n\n" + TEXT

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The fact whose quoted span does not occur is not among the kept facts.
    kept_quotes = [field(field(f, "evidence"), "quote") for f in facts]
    kept_names = [field(f, "entity_name") for f in facts]
    assert BAD_ITEM["quote"] not in kept_quotes
    assert "John Smith" not in kept_names

    # The valid fact is still kept.
    assert "Acme Corp" in kept_names

    # The report lists it as rejected with reason span_not_found.
    matching = [
        r for r in rejected
        if field(r, "reason") == "span_not_found"
        and field(field(r, "item"), "quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rej = matching[0]
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    item = field(rej, "item")
    assert field(item, "entity_name") == "John Smith"
    assert field(item, "kind") == "entity"
    assert field(item, "entity_type") == "person"

    # The good fact was not rejected.
    assert not any(
        field(field(r, "item"), "quote") == GOOD_ITEM["quote"] for r in rejected
    )