# hotdocs-criterion: sha256:f567d072fc5253d836f96160e356788da266deb29ddb744730f8dfffaf38ce99
import hashlib
import json
from pathlib import Path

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


def _dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _batch(build, entity):
    found = [b for b in field(build, "batches") if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _column(batch, name):
    return list(field(batch, "columns")).index(name)


def _read_records(path):
    lines = [ln for ln in path.read_text(encoding="utf-8").split("\n") if ln.strip()]
    return [json.loads(ln) for ln in lines]


def test_ac_lpipe_007_matched_passes_share_one_claim(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    led = d / "led"

    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}

    # Expected claim id of the first observation, from the documented formulas.
    digest1 = hashlib.sha256(_dumps([[fa, None]]).encode("utf-8")).hexdigest()[:16]
    assert ledger_pipeline.output_digest([[fa, None]]) == digest1
    run1 = _h16("|".join(["s", "h", "m", "p", "1", digest1]))
    obs1 = _h16(run1 + "|" + _dumps(fa))
    expected_claim_id = _h16("claim|" + obs1)

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root))

    assert field(build, "open") == 0
    assert dict(field(build, "open_by_kind")) == {}

    claims_path = led / "claims.jsonl"
    records = _read_records(claims_path)
    assert len(records) == 2
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    claim_batch = _batch(build, "claim")
    claim_rows = [list(r) for r in field(claim_batch, "rows")]
    assert len(claim_rows) == 1
    assert claim_rows[0][_column(claim_batch, "claim_key")] == "entity|decision|jog-dial for volume"
    assert claim_rows[0][_column(claim_batch, "claim_id")] == expected_claim_id

    value_batch = _batch(build, "claim_value")
    vi = _column(value_batch, "value")
    values = [list(r)[vi] for r in field(value_batch, "rows")]
    assert values == ["jog-dial for volume", "jog-dial as volume control"]

    join_batch = _batch(build, "claim_join")
    join_rows = [list(r) for r in field(join_batch, "rows")]
    assert len(join_rows) == 1
    assert join_rows[0][_column(join_batch, "wording")] == "jog-dial as volume control"

    before_bytes = claims_path.read_bytes()

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T12:00:00Z", repo_root=str(repo_root))

    assert claims_path.read_bytes() == before_bytes
    claim_batch2 = _batch(build2, "claim")
    claim_rows2 = [list(r) for r in field(claim_batch2, "rows")]
    assert claim_rows2 == claim_rows