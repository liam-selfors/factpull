# hotdocs-criterion: sha256:e24d8e89c7a79dba6eacd97f2f82bc046ddbe4672105db9ee30b16e017c729f3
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


def _dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _column(batch, row, name):
    cols = list(field(batch, "columns"))
    return row[cols.index(name)]


def test_ac_lpipe_007(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
    led = d / "led"

    # Expected ids, computed from the documented formulas.
    digest1 = _sha16(_dumps(x1["facts"]))
    run1 = _sha16("|".join(["s", "h", "m", "p", "1", digest1]))
    obs1 = _sha16(run1 + "|" + _dumps(fa))
    expected_claim_id = _sha16("claim|" + obs1)

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root),
    )

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    claims_path = led / "claims.jsonl"
    raw = claims_path.read_bytes()
    records = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    assert len(records) == 2
    assert records[0]["observation_id"] == obs1
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    batches = list(field(build, "batches"))

    claim_batch = _batch(batches, "claim")
    claim_rows = [list(r) for r in field(claim_batch, "rows")]
    assert len(claim_rows) == 1
    assert _column(claim_batch, claim_rows[0], "claim_key") == "entity|decision|jog-dial for volume"
    assert _column(claim_batch, claim_rows[0], "claim_id") == expected_claim_id

    value_batch = _batch(batches, "claim_value")
    values = [_column(value_batch, list(r), "value") for r in field(value_batch, "rows")]
    assert values == ["jog-dial for volume", "jog-dial as volume control"]

    join_batch = _batch(batches, "claim_join")
    join_rows = [list(r) for r in field(join_batch, "rows")]
    assert len(join_rows) == 1
    assert _column(join_batch, join_rows[0], "wording") == "jog-dial as volume control"

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T12:00:00Z", repo_root=str(repo_root),
    )

    assert claims_path.read_bytes() == raw
    claim_batch2 = _batch(list(field(build2, "batches")), "claim")
    claim_rows2 = [list(r) for r in field(claim_batch2, "rows")]
    assert list(field(claim_batch2, "columns")) == list(field(claim_batch, "columns"))
    assert claim_rows2 == claim_rows