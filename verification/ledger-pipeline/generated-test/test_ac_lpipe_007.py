# hotdocs-criterion: sha256:9f8b56a0c73f51e913eb42bbf342b2f0e78159b6ed755450d497f4754ca30c8f
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _digest(obj):
    return _sha16(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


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


def test_ac_lpipe_007(tmp_path):
    d = tmp_path
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
    led = d / "led"

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert field(build, "open_by_kind") == {}

    run1 = _sha16("|".join(["s", "h", "m", "p", "1", _digest([[fa, None]])]))
    obs_a = _sha16(run1 + "|" + json.dumps(fa, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    expected_claim_id = _sha16("claim|" + obs_a)

    claims_path = led / "claims.jsonl"
    claims_bytes = claims_path.read_bytes()
    records = [json.loads(line) for line in claims_bytes.decode("utf-8").splitlines() if line.strip()]
    assert len(records) == 2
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

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == claims_bytes
    claim_rows2 = _rows_as_dicts(_batch(build2, "claim"))
    assert len(claim_rows2) == 1
    assert claim_rows2[0] == claim_rows[0]