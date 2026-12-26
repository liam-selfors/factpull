# hotdocs-criterion: sha256:81473588210832092370d36e5278548a85389a00827f199361378c95a905bf3a
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and is not kept among the facts."""

import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    "quote": "Globex Industries signed the lease",
    "confidence": 0.9,
}


def make_stub(log_path):
    def stub_call(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    return stub_call


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    log_path = tmp_path / "calls.log"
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
    assert TEXT.find(BAD_ITEM["quote"]) == -1

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=make_stub(str(log_path)),
        cache_dir=None,
        repo_root=str(tmp_path),
    )

    # The stub was consulted exactly once for the one chunk.
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0])["prompt"] == "Source: " + SOURCE_ID + "\n\n" + TEXT

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The bad fact is not among the kept facts.
    kept_quotes = [field(field(f, "evidence"), "quote") for f in facts]
    kept_names = [field(f, "entity_name") for f in facts]
    assert BAD_ITEM["quote"] not in kept_quotes
    assert BAD_ITEM["entity_name"] not in kept_names

    # Sanity: the good fact (span present) is kept.
    assert "Acme Corp" in kept_quotes

    # The report lists the bad fact as rejected with reason span_not_found.
    matching = [
        r
        for r in rejected
        if field(r, "reason") == "span_not_found"
        and field(field(r, "item"), "quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rejection = matching[0]
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0
    item = field(rejection, "item")
    assert field(item, "entity_name") == BAD_ITEM["entity_name"]
    assert field(item, "kind") == BAD_ITEM["kind"]

    # The good fact is not reported as rejected.
    assert not any(
        field(field(r, "item"), "quote") == GOOD_ITEM["quote"] for r in rejected
    )