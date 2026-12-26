# hotdocs-criterion: sha256:db8351c1a11c714e6d0223ad5e1d54a1e56e8dc3cc8d1cd7cb5ac890745cfa65
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _digest(facts):
    return _sha16(json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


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


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _column(batch, name):
    rows = field(batch, "rows")
    idx = list(field(batch, "columns")).index(name)
    return [row[idx] for row in rows]


def test_ac_lpipe_007_two_wordings_one_claim_id(tmp_path):
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
    led = tmp_path / "led"

    # Expected first observation's id and its claim id.
    run1 = _sha16("|".join(["s", "h", "m", "p", "1", _digest([[fa, None]])]))
    obs1 = _sha16(run1 + "|" + json.dumps(fa, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    cid = _sha16("claim|" + obs1)

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    claims_path = led / "claims.jsonl"
    raw = claims_path.read_bytes()
    lines = [ln for ln in raw.decode("utf-8").split("\n") if ln.strip()]
    records = [json.loads(ln) for ln in lines]
    assert len(records) == 2
    assert records[0]["observation_id"] == obs1
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == cid
    assert records[1]["claim_id"] == cid

    batches = field(build, "batches")
    claim = _batch(batches, "claim")
    claim_rows = field(claim, "rows")
    assert len(claim_rows) == 1
    assert _column(claim, "claim_key") == ["entity|decision|jog-dial for volume"]
    assert _column(claim, "claim_id") == [cid]
    first_claim_row = list(claim_rows[0])

    claim_value = _batch(batches, "claim_value")
    assert _column(claim_value, "value") == ["jog-dial for volume", "jog-dial as volume control"]

    claim_join = _batch(batches, "claim_join")
    assert len(field(claim_join, "rows")) == 1
    assert _column(claim_join, "wording") == ["jog-dial as volume control"]

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == raw
    claim2 = _batch(field(build2, "batches"), "claim")
    rows2 = field(claim2, "rows")
    assert len(rows2) == 1
    assert list(rows2[0]) == first_claim_row