# hotdocs-criterion: sha256:f3f70d44236ceff6e3a150a899cdffea6e3029da0daf6e1cf1022a79ae4bc893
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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _dumps(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, "expected one batch named " + entity
    return found[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, list(row))) for row in field(batch, "rows")]


def test_ac_lpipe_007_two_passes_naming_one_claim_share_an_id(tmp_path):
    d = tmp_path
    led = d / "led"
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    # Expected ids, from the documented formulas.
    digest1 = _sha16(_dumps([[fa, None]]))
    assert ledger_pipeline.output_digest([[fa, None]]) == digest1
    run1 = _sha16("|".join(["s", "h", "m", "p", str(1), digest1]))
    obs1 = _sha16(run1 + "|" + _dumps(fa))
    expected_claim_id = _sha16("claim|" + obs1)

    claims_path = led / "claims.jsonl"
    raw = claims_path.read_bytes()
    lines = [ln for ln in raw.decode("utf-8").split("\n") if ln.strip()]
    records = [json.loads(ln) for ln in lines]
    assert len(records) == 2
    assert records[0]["observation_id"] == obs1
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    batches = list(field(build, "batches"))

    claim_rows = _rows_as_dicts(_batch(batches, "claim"))
    assert len(claim_rows) == 1
    assert claim_rows[0]["claim_key"] == "entity|decision|jog-dial for volume"
    assert claim_rows[0]["claim_id"] == expected_claim_id

    value_rows = _rows_as_dicts(_batch(batches, "claim_value"))
    assert [r["value"] for r in value_rows] == ["jog-dial for volume", "jog-dial as volume control"]

    join_rows = _rows_as_dicts(_batch(batches, "claim_join"))
    assert len(join_rows) == 1
    assert join_rows[0]["wording"] == "jog-dial as volume control"

    first_claim_row = claim_rows[0]

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == raw
    claim_rows2 = _rows_as_dicts(_batch(list(field(build2, "batches")), "claim"))
    assert len(claim_rows2) == 1
    assert claim_rows2[0] == first_claim_row