# hotdocs-criterion: sha256:633d8eafd9b2a8355da711946e241f09874106f7f892abc267de47694705c8a7
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and is not among the kept facts."""

import json

import fact_extractor
import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"


def _chunk():
    return fp_records.Chunk(
        source_id=SOURCE_ID,
        index=0,
        start=0,
        end=len(TEXT),
        text=TEXT,
        page=None,
    )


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

    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    result = fact_extractor.extract(
        [_chunk()],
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

    # The bad fact is not among the kept facts.
    kept_quotes = [field(field(f, "evidence"), "quote") for f in facts]
    kept_names = [field(f, "entity_name") for f in facts]
    assert BAD_ITEM["quote"] not in kept_quotes
    assert BAD_ITEM["entity_name"] not in kept_names

    # The good fact is kept, so the run did produce a facts list.
    assert "Acme Corp" in kept_quotes

    # Written out as a facts file, the bad fact is absent.
    facts_path = tmp_path / "facts.jsonl"
    with open(facts_path, "w", encoding="utf-8") as fh:
        for f in facts:
            ev = field(f, "evidence")
            fh.write(
                json.dumps(
                    {
                        "kind": field(f, "kind"),
                        "entity_type": field(f, "entity_type"),
                        "entity_name": field(f, "entity_name"),
                        "quote": field(ev, "quote"),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    written = facts_path.read_text(encoding="utf-8")
    assert "Globex Industries" not in written

    # The report lists it as rejected with reason span_not_found.
    matching = [
        r
        for r in rejected
        if field(r, "reason") == "span_not_found"
        and field(field(r, "item") if True else None, "quote") == BAD_ITEM["quote"]
    ]
    assert len(matching) == 1
    rej = matching[0]
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    item = field(rej, "item")
    assert field(item, "entity_name") == BAD_ITEM["entity_name"]

    # The good fact was not rejected.
    assert all(field(field(r, "item"), "quote") != "Acme Corp" for r in rejected)