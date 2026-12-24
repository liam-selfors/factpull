# hotdocs-criterion: sha256:f89c7c9c3668bfb46be17b42cd7d4c791df61b4a463bc9aac51663ca3efc46bc
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _fact(name, start, end):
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


def _batch(build, entity):
    found = [b for b in field(build, "batches") if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def test_ac_lpipe_007_two_wordings_of_one_claim_are_matched_and_stable(tmp_path):
    d = tmp_path
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
    led = d / "led"

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(d),
    )

    assert field(build, "open") == 0
    assert field(build, "open_by_kind") == {}

    # Expected first observation id and its claim id, computed from the spec.
    digest1 = _sha16(_dumps([[fa, None]]))
    run1 = _sha16("|".join(["s", "h", "m", "p", "1", digest1]))
    obs_a = _sha16(run1 + "|" + _dumps(fa))
    expected_claim_id = _sha16("claim|" + obs_a)

    claims_path = led / "claims.jsonl"
    raw = claims_path.read_bytes()
    lines = [ln for ln in raw.decode("utf-8").split("\n") if ln.strip()]
    assert len(lines) == 2
    records = [json.loads(ln) for ln in lines]
    assert records[0]["observation_id"] == obs_a
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    claim_rows = _rows_as_dicts(_batch(build, "claim"))
    assert len(claim_rows) == 1
    assert claim_rows[0]["claim_key"] == "entity|decision|jog-dial for volume"
    assert claim_rows[0]["claim_id"] == expected_claim_id

    value_rows = _rows_as_dicts(_batch(build, "claim_value"))
    assert [r["value"] for r in value_rows] == ["jog-dial for volume", "jog-dial as volume control"]

    join_rows = _rows_as_dicts(_batch(build, "claim_join"))
    assert len(join_rows) == 1
    assert join_rows[0]["wording"] == "jog-dial as volume control"

    first_claim_row = list(field(_batch(build, "claim"), "rows")[0])

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T12:00:00Z", repo_root=str(d),
    )

    assert claims_path.read_bytes() == raw
    claim_batch2 = _batch(build2, "claim")
    rows2 = field(claim_batch2, "rows")
    assert len(rows2) == 1
    assert list(rows2[0]) == first_claim_row