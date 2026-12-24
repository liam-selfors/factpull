# hotdocs-criterion: sha256:6aaf011faf1df850308dfa21e3365d0b288b08f439bdadf3aeb64adcf516271d
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and never reaches the facts file."""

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
    "confidence": 0.95,
}

BAD_ITEM = {
    "kind": "entity",
    "entity_type": "organization",
    "entity_name": "Globex Industries",
    "quote": "Globex Industries signed the lease",
    "confidence": 0.95,
}


def make_stub(log_path):
    def stub_call(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    return stub_call


def test_fact_with_missing_span_is_rejected_span_not_found(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=make_stub(str(log_path)),
        cache_dir=None,
        repo_root=str(repo_root),
    )

    # The stub model was actually consulted.
    assert log_path.is_file()
    calls = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The facts file: write what extraction kept and read it back.
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))
    stored = fp_records.read_facts(str(facts_path))

    stored_names = [field(f, "entity_name") for f in stored]
    stored_quotes = [field(field(f, "evidence"), "quote") for f in stored]
    assert "Globex Industries" not in stored_names
    assert BAD_ITEM["quote"] not in stored_quotes
    for line in facts_path.read_text(encoding="utf-8").splitlines():
        assert "Globex Industries" not in line

    # The fact whose span does occur is kept (the run did extract).
    assert "Acme Corp" in stored_names

    # The run's report lists the bad fact as rejected with span_not_found.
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
    assert field(item, "entity_name") == "Globex Industries"
    assert field(item, "kind") == "entity"

    # The good fact is not reported as rejected.
    assert not any(
        field(field(r, "item"), "quote") == GOOD_ITEM["quote"] for r in rejected
    )