# hotdocs-criterion: sha256:2ec717022a9356f52b420c9da647d147385cc6e3788badeff70bed3d755b62bd
import hashlib
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def _fact(**kw):
    base = {
        "kind": None,
        "entity_type": None,
        "entity_name": None,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }
    base.update(kw)
    return base


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def test_record_and_detect_counts_with_prior_resolution(tmp_path):
    sup = _fact(
        kind="relationship",
        entity_type="decision",
        entity_name="Remove LCD",
        relation="supersedes",
        target_type="decision",
        target_name="Basic LCD",
    )
    t2 = _fact(
        kind="attribute",
        entity_type="decision",
        entity_name="Case",
        attribute="thickness",
        value="2 cm",
    )
    t3 = _fact(
        kind="attribute",
        entity_type="decision",
        entity_name="Case",
        attribute="thickness",
        value="3 cm",
    )
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[sup, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[sup, None], [t3, None]]}

    d = tmp_path / "ledger"
    d.mkdir()
    claim_key = "attribute|decision|case|thickness"
    event = {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": _discrepancy_id("value_conflict", claim_key),
        "action": "resolved",
        "actor": "person:liam",
        "note": "checked",
        "value": "3 cm",
        "fingerprint": "2 cm|3 cm",
    }
    (d / "audit.jsonl").write_text(
        json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(d), model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 4
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    assert field(build, "resolved") == 1
    assert dict(field(build, "open_by_kind")) == {}

    batches = field(build, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    cb = claim_batches[0]
    columns = list(field(cb, "columns"))
    key_i = columns.index("claim_key")
    cur_i = columns.index("current_value")
    rows = [r for r in field(cb, "rows") if r[key_i] == claim_key]
    assert len(rows) == 1
    assert rows[0][cur_i] == "3 cm"

    lines = [
        ln for ln in (d / "audit.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    events = [json.loads(ln) for ln in lines]
    assert len(events) == 2
    assert events[1]["action"] == "accepted"