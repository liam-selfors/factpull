# hotdocs-criterion: sha256:c5159c314eccb8c5166be026b486a73c91497929004000c78aa1944cee1e41a4
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, entity_name, attribute=None, value=None, relation=None,
          target_type=None, target_name=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(),
    }


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_002_counts_and_resolved_value(tmp_path):
    sup = _fact("relationship", "decision", "Remove LCD", relation="supersedes",
                target_type="decision", target_name="Basic LCD")
    t2 = _fact("attribute", "decision", "Case", attribute="thickness", value="2 cm")
    t3 = _fact("attribute", "decision", "Case", attribute="thickness", value="3 cm")

    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[sup, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[sup, None], [t3, None]]}

    d = tmp_path / "ledger"
    d.mkdir()
    key = "attribute|decision|case|thickness"
    e0 = {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": _discrepancy_id("value_conflict", key),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "3 cm",
        "fingerprint": "2 cm|3 cm",
    }
    with open(d / "audit.jsonl", "w", encoding="utf-8") as fh:
        fh.write(json.dumps(e0, ensure_ascii=False, sort_keys=True) + "\n")

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(d), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 4
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    assert field(build, "resolved") == 1
    assert dict(field(build, "open_by_kind")) == {}

    claim_batches = [b for b in field(build, "batches") if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    matching = [r for r in rows if r[ki] == key]
    assert len(matching) == 1
    assert matching[0][vi] == "3 cm"

    with open(d / "audit.jsonl", encoding="utf-8") as fh:
        events = [json.loads(line) for line in fh if line.strip()]
    assert len(events) == 2
    assert events[0]["event_id"] == "e0"
    assert events[1]["action"] == "accepted"