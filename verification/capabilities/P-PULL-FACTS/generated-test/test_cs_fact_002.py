# hotdocs-criterion: sha256:ab26663ad8f9d648822f7bd589b7b5108edd12874292267c31682c12203cad3c
"""CS-FACT-002: a fact whose quoted span is not in its chunk is rejected
with reason "span_not_found" and is not kept among the extracted facts."""

import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."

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
    "confidence": 0.9,
}


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID,
        index=0,
        start=0,
        end=len(TEXT),
        text=TEXT,
        page=None,
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(tmp_path),
    )

    # The stub model was actually consulted.
    assert log_path.is_file()
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The fact with the missing span is not among the facts written out.
    names = [field(f, "entity_name") for f in facts]
    quotes = [field(field(f, "evidence"), "quote") for f in facts]
    assert BAD_ITEM["entity_name"] not in names
    assert BAD_ITEM["quote"] not in quotes

    # The valid fact is kept, so the rejection is selective.
    assert GOOD_ITEM["entity_name"] in names

    # The report lists the bad fact as rejected with reason span_not_found.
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
        assert field(r, "item").get("quote") != GOOD_ITEM["quote"]