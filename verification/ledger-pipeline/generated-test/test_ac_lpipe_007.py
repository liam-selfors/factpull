# hotdocs-criterion: sha256:4e110d26319937322fd24b057f42f4560768b22535df93728419dbcc362df1d5
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _h16(text):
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


def _batch(build, name):
    for b in field(build, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch named " + name)


def _rows_as_dicts(batch):
    cols = list(field(batch, "columns"))
    return [dict(zip(cols, row)) for row in field(batch, "rows")]


def test_ac_lpipe_007(tmp_path):
    d = tmp_path
    led = d / "led"
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}

    # Expected ids, computed from the documented formulas.
    digest1 = _h16(_dumps([[fa, None]]))
    assert ledger_pipeline.output_digest([[fa, None]]) == digest1
    run1 = _h16("|".join(["s", "h", "m", "p", "1", digest1]))
    obs_a = _h16(run1 + "|" + _dumps(fa))
    expected_claim_id = _h16("claim|" + obs_a)

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    claims_path = led / "claims.jsonl"
    raw = claims_path.read_bytes()
    records = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    assert len(records) == 2
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id
    assert records[0]["observation_id"] == obs_a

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

    assert claims_path.read_bytes() == raw
    claim_rows2 = _rows_as_dicts(_batch(build2, "claim"))
    assert claim_rows2 == claim_rows