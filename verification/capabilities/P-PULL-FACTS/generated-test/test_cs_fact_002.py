# hotdocs-criterion: sha256:f52aeb0f8b3f7888f5708dfb00616d377027ba8fce058dadf61e80b6b7e51974
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and does not reach the facts file.

The extraction step of "factpull extract" is driven through the
fact-extractor's public `extract` with a model stub passed as `call`; the
kept facts are written as the facts file with fp-records' `write_facts`,
and the rejections are the run's report.
"""

import dataclasses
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
    "quote": "Globex Industries signed the deal",
    "confidence": 0.9,
}


def as_local_fact(fact):
    if isinstance(fact, dict):
        d = fact
    elif dataclasses.is_dataclass(fact):
        d = dataclasses.asdict(fact)
    else:
        d = fp_records.to_dict(fact)
    return fp_records.fact_from_dict(d)


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    chunk = fp_records.chunk_from_dict(
        {
            "source_id": SOURCE_ID,
            "index": 0,
            "start": 0,
            "end": len(TEXT),
            "text": TEXT,
            "page": None,
        }
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(repo_root),
    )

    # The stub was actually consulted.
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1

    facts = [as_local_fact(f) for f in field(result, "facts")]
    rejected = list(field(result, "rejected"))

    # The facts file holds the kept facts only.
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))
    written = fp_records.read_facts(str(facts_path))

    def quote_of(fact):
        return field(field(fact, "evidence"), "quote")

    def name_of(fact):
        return field(fact, "entity_name")

    assert all(quote_of(f) != BAD_ITEM["quote"] for f in written)
    assert all(name_of(f) != BAD_ITEM["entity_name"] for f in written)
    raw_lines = facts_path.read_text(encoding="utf-8")
    assert BAD_ITEM["quote"] not in raw_lines
    assert BAD_ITEM["entity_name"] not in raw_lines

    # The good fact is kept, so the run did extract.
    assert any(name_of(f) == "Acme Corp" for f in written)

    # The report lists the bad fact as rejected with reason span_not_found.
    matching = [
        r
        for r in rejected
        if field(r, "reason") == "span_not_found"
        and isinstance(field(r, "item"), dict)
        and field(r, "item").get("quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rejection = matching[0]
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0
    assert field(rejection, "item") == BAD_ITEM

    # The good fact is not reported as rejected.
    assert all(
        not (isinstance(field(r, "item"), dict) and field(r, "item").get("quote") == GOOD_ITEM["quote"])
        for r in rejected
    )