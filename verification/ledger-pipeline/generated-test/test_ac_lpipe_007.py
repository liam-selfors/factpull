# hotdocs-criterion: sha256:6d19d0bb55ab66be73cfa9e207cacc28c7813b6e58958b822fb1e3ca20e1e594
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _digest(obj):
    return _h16(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _batch(build, name):
    for b in field(build, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + name)


def _col(batch, row, name):
    return row[list(field(batch, "columns")).index(name)]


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
    assert dict(field(build, "open_by_kind")) == {}

    # Expected claim id: claim_id(observation_id of the first observation)
    digest1 = _digest([[fa, None]])
    assert ledger_pipeline.output_digest([[fa, None]]) == digest1
    run1 = _h16("|".join(["s", "h", "m", "p", "1", digest1]))
    obs1 = _h16(run1 + "|" + json.dumps(fa, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    expected_cid = _h16("claim|" + obs1)

    claims_path = led / "claims.jsonl"
    raw1 = claims_path.read_bytes()
    records = [json.loads(line) for line in raw1.decode("utf-8").splitlines() if line.strip()]
    assert len(records) == 2
    assert records[0]["observation_id"] == obs1
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_cid
    assert records[1]["claim_id"] == expected_cid

    claim_b = _batch(build, "claim")
    claim_rows = [list(r) for r in field(claim_b, "rows")]
    assert len(claim_rows) == 1
    assert _col(claim_b, claim_rows[0], "claim_key") == "entity|decision|jog-dial for volume"
    assert _col(claim_b, claim_rows[0], "claim_id") == expected_cid

    cv_b = _batch(build, "claim_value")
    values = [_col(cv_b, r, "value") for r in field(cv_b, "rows")]
    assert values == ["jog-dial for volume", "jog-dial as volume control"]

    cj_b = _batch(build, "claim_join")
    cj_rows = list(field(cj_b, "rows"))
    assert len(cj_rows) == 1
    assert _col(cj_b, cj_rows[0], "wording") == "jog-dial as volume control"

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == raw1
    claim_b2 = _batch(build2, "claim")
    claim_rows2 = [list(r) for r in field(claim_b2, "rows")]
    assert list(field(claim_b2, "columns")) == list(field(claim_b, "columns"))
    assert claim_rows2 == claim_rows