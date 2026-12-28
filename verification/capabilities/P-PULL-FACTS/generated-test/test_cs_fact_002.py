# hotdocs-criterion: sha256:047d1aa1f84ff0ce71fbdbb8b39c5d6fd5ca1be2376389df71698f70a13474d3
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and is not kept in the facts file."""

import dataclasses
import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return value


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"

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
    "quote": "Globex Industries signed the deal",
    "confidence": 0.95,
}


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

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
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # Write the kept facts as the facts file (JSON Lines) and read it back.
    facts_path = tmp_path / "facts.jsonl"
    with open(facts_path, "w", encoding="utf-8") as fh:
        for fact in facts:
            fh.write(json.dumps(as_plain(fact), ensure_ascii=False) + "\n")
    stored = [
        json.loads(line)
        for line in facts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    # The bad fact is not in the facts file.
    for fact in stored:
        assert fact["entity_name"] != BAD_ITEM["entity_name"]
        assert fact["evidence"]["quote"] != BAD_ITEM["quote"]
    # The good fact is kept, so the run did work.
    assert any(
        fact["entity_name"] == "Acme Corp" and fact["evidence"]["quote"] == "Acme Corp"
        for fact in stored
    )

    # The report lists the bad fact as rejected with reason span_not_found.
    span_rejections = [r for r in rejected if field(r, "reason") == "span_not_found"]
    assert len(span_rejections) == 1
    rejection = span_rejections[0]
    item = as_plain(field(rejection, "item"))
    assert item["quote"] == BAD_ITEM["quote"]
    assert item["entity_name"] == BAD_ITEM["entity_name"]
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0

    # The good fact was not rejected.
    for r in rejected:
        assert as_plain(field(r, "item")).get("quote") != GOOD_ITEM["quote"]