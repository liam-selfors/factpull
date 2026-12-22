# hotdocs-criterion: sha256:d2071d87814fa6a01fc49d3614e2923cd1db90007d437acf20107b01aa6a0fe3
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and never reaches the facts file."""

import json
import os

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "sources/memo.md"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
GOOD_QUOTE = "Acme Corp"
BAD_QUOTE = "Globex Industries signed the contract"


def _items():
    return [
        {
            "kind": "entity",
            "entity_type": "organization",
            "entity_name": "Globex Industries",
            "quote": BAD_QUOTE,
            "confidence": 0.95,
        },
        {
            "kind": "entity",
            "entity_type": "organization",
            "entity_name": "Acme Corp",
            "quote": GOOD_QUOTE,
            "confidence": 0.95,
        },
    ]


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    log_path = str(tmp_path / "calls.log")

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": _items()}

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )

    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        min_confidence=0.5,
        repo_root=repo_root,
    )

    # The stub model was actually called.
    with open(log_path, encoding="utf-8") as fh:
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    assert len(lines) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The bad fact is not among the kept facts.
    for fact in facts:
        ev = field(fact, "evidence")
        assert field(ev, "quote") != BAD_QUOTE
        assert field(fact, "entity_name") != "Globex Industries"

    # The good fact is kept, so the rejection is specific to the missing span.
    assert any(field(field(f, "evidence"), "quote") == GOOD_QUOTE for f in facts)

    # The report lists the bad fact as rejected with reason span_not_found.
    matching = []
    for rej in rejected:
        item = field(rej, "item")
        quote = item["quote"] if isinstance(item, dict) else getattr(item, "quote")
        if quote == BAD_QUOTE:
            matching.append(rej)
    assert len(matching) == 1
    rej = matching[0]
    assert field(rej, "reason") == "span_not_found"
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    item = field(rej, "item")
    assert (item["entity_name"] if isinstance(item, dict) else getattr(item, "entity_name")) == "Globex Industries"

    # The good fact is not rejected.
    for r in rejected:
        it = field(r, "item")
        q = it["quote"] if isinstance(it, dict) else getattr(it, "quote")
        assert q != GOOD_QUOTE

    # Written as a facts file, the bad fact does not appear in it.
    facts_path = str(tmp_path / "facts.jsonl")
    fp_records.write_facts(facts, facts_path)
    with open(facts_path, encoding="utf-8") as fh:
        content = fh.read()
    assert BAD_QUOTE not in content
    assert "Globex Industries" not in content
    read_back = fp_records.read_facts(facts_path)
    assert len(read_back) == len(facts)
    for fact in read_back:
        assert field(field(fact, "evidence"), "quote") != BAD_QUOTE