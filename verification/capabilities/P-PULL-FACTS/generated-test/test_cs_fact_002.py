# hotdocs-criterion: sha256:6ee9c3016cb96da8e17583a480e2a35f33a520824f3e1bf23a4cc9ccbad420d5
import dataclasses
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


def _as_dict(value):
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return dict(vars(value))


def test_cs_fact_002_span_not_found_is_rejected(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    assert BAD_ITEM["quote"] not in TEXT
    assert GOOD_ITEM["quote"] in TEXT

    calls = []

    def stub_call(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        calls.append(prompt)
        return {"facts": [dict(GOOD_ITEM), dict(BAD_ITEM)]}

    chunk = fp_records.chunk_from_dict(
        {"source_id": SOURCE_ID, "index": 0, "start": 0, "end": len(TEXT),
         "text": TEXT, "page": None}
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(repo_root),
    )

    assert len(calls) == 1

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # The bad fact is not among the kept facts.
    names = [field(f, "entity_name") for f in facts]
    assert "Globex Industries" not in names
    for f in facts:
        ev = field(f, "evidence")
        assert field(ev, "quote") != BAD_ITEM["quote"]
    # The good one is kept, so extraction itself worked.
    assert "Acme Corp" in names

    # The facts file holds no trace of the rejected fact.
    facts_path = tmp_path / "facts.jsonl"
    rebuilt = [fp_records.fact_from_dict(_as_dict(f)) for f in facts]
    fp_records.write_facts(rebuilt, str(facts_path))
    lines = [ln for ln in facts_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == len(facts)
    for ln in lines:
        d = json.loads(ln)
        assert d["entity_name"] != "Globex Industries"
        assert d["evidence"]["quote"] != BAD_ITEM["quote"]
    assert "Globex" not in facts_path.read_text(encoding="utf-8")

    # The report lists it as rejected with reason span_not_found.
    matching = [r for r in rejected
                if field(field(r, "item"), "quote") == BAD_ITEM["quote"]]
    assert len(matching) == 1
    rej = matching[0]
    assert field(rej, "reason") == "span_not_found"
    assert field(rej, "source_id") == SOURCE_ID
    assert field(rej, "chunk_index") == 0
    assert dict(field(rej, "item")) == BAD_ITEM

    # The good fact was not rejected.
    for r in rejected:
        assert field(field(r, "item"), "quote") != GOOD_ITEM["quote"]