# hotdocs-criterion: sha256:ef113b8a9507c3ec3134f6b192cdd38fe9a556b9f68c59462e40338b0e8ebb79
"""CS-FACT-002: a fact whose quoted span is not in its chunk is rejected
with reason "span_not_found" and never reaches the facts file."""

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "sources/memo.md"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
BAD_QUOTE = "Globex Inc acquired Initech for 9 million"
GOOD_QUOTE = "Acme Corp"


def _bad_item():
    return {
        "kind": "entity",
        "entity_type": "organization",
        "entity_name": "Globex Inc",
        "quote": BAD_QUOTE,
        "confidence": 0.9,
    }


def _good_item():
    return {
        "kind": "entity",
        "entity_type": "organization",
        "entity_name": "Acme Corp",
        "quote": GOOD_QUOTE,
        "confidence": 0.9,
    }


def test_fact_with_span_not_in_chunk_is_rejected(tmp_path):
    assert BAD_QUOTE not in TEXT
    assert GOOD_QUOTE in TEXT

    chunk = fp_records.chunk_from_dict({
        "source_id": SOURCE_ID,
        "index": 0,
        "start": 0,
        "end": len(TEXT),
        "text": TEXT,
        "page": None,
    })

    calls = []

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        calls.append({"system": system, "prompt": prompt, "model": model})
        return {"facts": [_bad_item(), _good_item()]}

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(tmp_path),
    )

    # The stand-in model was asked about the chunk.
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The facts file holds the extraction's kept facts.
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))
    written = fp_records.read_facts(str(facts_path))

    written_quotes = [field(field(f, "evidence"), "quote") for f in written]
    written_names = [field(f, "entity_name") for f in written]

    # That fact is not in the facts file.
    assert BAD_QUOTE not in written_quotes
    assert "Globex Inc" not in written_names
    assert BAD_QUOTE not in facts_path.read_text(encoding="utf-8")

    # The valid fact of the same run is still kept, so the run itself worked.
    assert GOOD_QUOTE in written_quotes

    # The run's report lists it as rejected with reason "span_not_found".
    matching = [
        r for r in rejected
        if field(field(r, "item"), "quote") == BAD_QUOTE
    ]
    assert len(matching) == 1
    rejection = matching[0]
    assert field(rejection, "reason") == "span_not_found"
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0
    item = field(rejection, "item")
    assert field(item, "entity_name") == "Globex Inc"
    assert field(item, "kind") == "entity"

    # The valid fact was not rejected.
    assert not any(
        field(field(r, "item"), "quote") == GOOD_QUOTE for r in rejected
    )