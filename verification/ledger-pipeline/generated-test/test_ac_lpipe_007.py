# hotdocs-criterion: sha256:4574df166ad8651007b27a65e3d9fb6c99d1daff966c806e702580fb1093ac82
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


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def test_ac_lpipe_007_two_passes_name_one_claim(tmp_path):
    fa = _fact("jog-dial for volume", 0, 30)
    fb = _fact("jog-dial as volume control", 10, 40)
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
    led = tmp_path / "led"

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    assert field(build, "open_by_kind") == {}

    # The first observation's id, computed per fact-ledger's documented rules.
    run1 = _sha16("|".join(["s", "h", "m", "p", "1", _digest(x1["facts"])]))
    obs1 = _sha16(run1 + "|" + json.dumps(fa, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    obs_lines = [l for l in (led / "observations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert json.loads(obs_lines[0])["observation_id"] == obs1
    expected_claim_id = _sha16("claim|" + obs1)

    claims_path = led / "claims.jsonl"
    claims_bytes = claims_path.read_bytes()
    records = [json.loads(l) for l in claims_bytes.decode("utf-8").splitlines() if l.strip()]
    assert len(records) == 2
    assert records[1]["rule"] == "match"
    assert records[0]["claim_id"] == expected_claim_id
    assert records[1]["claim_id"] == expected_claim_id

    batches = field(build, "batches")
    claim_rows = _rows_as_dicts(_batch(batches, "claim"))
    assert len(claim_rows) == 1
    assert claim_rows[0]["claim_key"] == "entity|decision|jog-dial for volume"
    assert claim_rows[0]["claim_id"] == expected_claim_id

    value_rows = _rows_as_dicts(_batch(batches, "claim_value"))
    assert [r["value"] for r in value_rows] == ["jog-dial for volume", "jog-dial as volume control"]

    join_rows = _rows_as_dicts(_batch(batches, "claim_join"))
    assert len(join_rows) == 1
    assert join_rows[0]["wording"] == "jog-dial as volume control"

    first_claim_row = list(field(_batch(batches, "claim"), "rows")[0])

    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )

    assert claims_path.read_bytes() == claims_bytes
    claim_batch2 = _batch(field(build2, "batches"), "claim")
    rows2 = field(claim_batch2, "rows")
    assert len(rows2) == 1
    assert list(rows2[0]) == first_claim_row