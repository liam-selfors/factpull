# hotdocs-criterion: sha256:a223dc797ff065673f4235388be79bfaac66c24c60e891819a722a2f647b1510
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(name, start, end):
    return {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def batch_for(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def column_values(batch, column):
    columns = list(field(batch, "columns"))
    i = columns.index(column)
    return [row[i] for row in field(batch, "rows")]


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def test_ac_lpipe_007_two_passes_name_one_claim(tmp_path):
    d = tmp_path
    led = d / "led"
    fa = make_fact("jog-dial for volume", 0, 30)
    fb = make_fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    observations = read_jsonl(led / "observations.jsonl")
    assert len(observations) >= 1
    first_oid = observations[0]["observation_id"]
    expected_claim_id = hashlib.sha256(("claim|" + first_oid).encode("utf-8")).hexdigest()[:16]

    claims_path = led / "claims.jsonl"
    records = read_jsonl(claims_path)
    assert len(records) == 2
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    batches = list(field(build, "batches"))
    claim_batch = batch_for(batches, "claim")
    claim_rows = list(field(claim_batch, "rows"))
    assert len(claim_rows) == 1
    assert column_values(claim_batch, "claim_key") == ["entity|decision|jog-dial for volume"]
    assert column_values(claim_batch, "claim_id") == [expected_claim_id]

    value_batch = batch_for(batches, "claim_value")
    assert column_values(value_batch, "value") == ["jog-dial for volume", "jog-dial as volume control"]

    join_batch = batch_for(batches, "claim_join")
    assert len(list(field(join_batch, "rows"))) == 1
    assert column_values(join_batch, "wording") == ["jog-dial as volume control"]

    claims_bytes = claims_path.read_bytes()
    first_claim_rows = [list(r) for r in claim_rows]

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == claims_bytes
    claim_batch2 = batch_for(list(field(build2, "batches")), "claim")
    assert [list(r) for r in field(claim_batch2, "rows")] == first_claim_rows