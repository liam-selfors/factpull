# hotdocs-criterion: sha256:4ee166a6ada6627fe0cfc7783f82f8f3586ba8c531a0784ce34260b7370ae2ce
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and never reaches the facts file."""

import dataclasses
import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_dict(obj):
    if isinstance(obj, dict):
        return obj
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return fp_records.to_dict(obj)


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
    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

    calls = []

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        calls.append({"system": system, "prompt": prompt, "model": model})
        return {"facts": [json.loads(json.dumps(GOOD_ITEM)), json.loads(json.dumps(BAD_ITEM))]}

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

    assert len(calls) == 1, "the model stub was expected to be called once"

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # Write the kept facts to a facts file and read them back.
    facts_path = tmp_path / "facts.jsonl"
    rebuilt = [fp_records.fact_from_dict(_as_dict(f)) for f in facts]
    fp_records.write_facts(rebuilt, str(facts_path))
    written = fp_records.read_facts(str(facts_path))

    quotes = [field(field(f, "evidence"), "quote") for f in written]
    names = [field(f, "entity_name") for f in written]
    assert BAD_ITEM["quote"] not in quotes
    assert BAD_ITEM["entity_name"] not in names
    # The good fact is still kept, so the rejection is specific to the bad span.
    assert GOOD_ITEM["quote"] in quotes
    assert len(written) == 1

    span_rejections = [r for r in rejected if field(r, "reason") == "span_not_found"]
    assert len(span_rejections) == 1
    rej = span_rejections[0]
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    assert field(rej, "item") == BAD_ITEM
    # Nothing else was rejected.
    assert len(rejected) == 1