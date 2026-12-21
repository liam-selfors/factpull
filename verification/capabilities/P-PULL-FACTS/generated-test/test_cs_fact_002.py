# hotdocs-criterion: sha256:fe670af1b8dc5ed397896a53011d93ca5b5686ef82d51fc7918c1bdf75dcd9f7
"""CS-FACT-002: a fact whose quoted span is not in its chunk is rejected.

Given a model stub that returns a fact whose quoted span does not occur
in its chunk, when extraction runs, that fact is not in the facts file
and the run's report lists it as rejected with reason "span_not_found".
"""

import json
import os

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CHUNK_TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."

GOOD_ITEM = {
    "kind": "entity",
    "entity_type": "company",
    "entity_name": "Acme Corp",
    "quote": "Acme Corp",
    "confidence": 0.95,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "company",
    "entity_name": "Globex Inc",
    "quote": "Globex Inc acquired Initech",
    "confidence": 0.95,
}


def make_stub(log_path):
    def stub_call(system, prompt, schema, *, model, cache_dir=None, timeout=300,
                  runner=None, environ=None):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    return stub_call


def test_span_not_found_fact_is_rejected_and_not_in_facts_file(tmp_path):
    log_path = str(tmp_path / "calls.log")
    chunk = fp_records.Chunk(
        source_id="sources/memo.txt",
        index=0,
        start=0,
        end=len(CHUNK_TEXT),
        text=CHUNK_TEXT,
        page=None,
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=make_stub(log_path),
        cache_dir=None,
        min_confidence=0.5,
    )

    # The stub was actually used.
    assert os.path.exists(log_path)
    with open(log_path, encoding="utf-8") as f:
        calls = [line for line in f.read().splitlines() if line.strip()]
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # Write the facts file as the extract run does, then read it back.
    facts_path = str(tmp_path / "facts.jsonl")
    fp_records.write_facts(facts, facts_path)
    with open(facts_path, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f.read().splitlines() if line.strip()]

    names_in_file = [line["entity_name"] for line in lines]
    quotes_in_file = [line["evidence"]["quote"] for line in lines]

    # The bad fact is not in the facts file.
    assert "Globex Inc" not in names_in_file
    assert BAD_ITEM["quote"] not in quotes_in_file
    for fact in facts:
        assert field(fact, "entity_name") != "Globex Inc"
        assert field(field(fact, "evidence"), "quote") != BAD_ITEM["quote"]

    # The good fact (span present) is kept, so rejection is selective.
    assert "Acme Corp" in names_in_file
    assert "Acme Corp" in quotes_in_file

    # The report lists the bad fact as rejected with reason span_not_found.
    span_rejections = [r for r in rejected if field(r, "reason") == "span_not_found"]
    assert len(span_rejections) == 1
    rejection = span_rejections[0]
    assert field(rejection, "item") == BAD_ITEM
    assert field(rejection, "source_id") == "sources/memo.txt"
    assert field(rejection, "chunk_index") == 0

    # The good fact is not listed as rejected.
    for r in rejected:
        assert field(r, "item") != GOOD_ITEM