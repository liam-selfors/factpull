# hotdocs-criterion: sha256:48c98c67b5f77565558e93c86bb153aa2d55c8c427a6a93d76606013f283ef00
"""CS-FACT-002: a fact whose quoted span is not in its chunk is rejected.

Given a model stub that returns a fact whose quoted span does not occur
in its chunk, when extraction runs, that fact is not in the facts file
and the run's report lists it as rejected with reason "span_not_found".
"""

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
    "confidence": 0.9,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Globex Industries",
    "quote": "Globex Industries signed the contract",
    "confidence": 0.95,
}


def test_span_not_found_fact_is_rejected_and_not_written(tmp_path):
    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

    log_path = tmp_path / "call.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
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
        repo_root=str(tmp_path),
    )

    # The stub ran exactly once, for the one non-empty chunk.
    calls = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # Write the facts file from the kept facts.
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))
    raw = facts_path.read_text(encoding="utf-8")

    # The bad fact is not in the facts file.
    assert BAD_ITEM["quote"] not in raw
    assert BAD_ITEM["entity_name"] not in raw
    read_back = fp_records.read_facts(str(facts_path))
    names = [field(f, "entity_name") for f in read_back]
    quotes = [field(field(f, "evidence"), "quote") for f in read_back]
    assert BAD_ITEM["entity_name"] not in names
    assert BAD_ITEM["quote"] not in quotes

    # The good fact is kept (the run did write real facts).
    assert GOOD_ITEM["entity_name"] in names

    # The report lists the bad fact as rejected with reason span_not_found.
    matching = [
        r for r in rejected
        if field(field(r, "item"), "quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rejection = matching[0]
    assert field(rejection, "reason") == "span_not_found"
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0
    item = field(rejection, "item")
    assert field(item, "entity_name") == BAD_ITEM["entity_name"]
    assert field(item, "kind") == BAD_ITEM["kind"]

    # The good fact was not rejected.
    assert not any(
        field(field(r, "item"), "quote") == GOOD_ITEM["quote"] for r in rejected
    )