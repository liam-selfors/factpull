# hotdocs-criterion: sha256:d968c7df58f3110ccfa848ad54fa26d3e1fd51a253d954db4e7b7f68fc857300
import hashlib
import json
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def _fact(**kw):
    fact = {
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
    fact.update(kw)
    return fact


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_002_record_and_detect_counts(tmp_path):
    sup = _fact(kind="relationship", entity_type="decision", entity_name="Remove LCD",
                relation="supersedes", target_type="decision", target_name="Basic LCD")
    t2 = _fact(kind="attribute", entity_type="decision", entity_name="Case",
               attribute="thickness", value="2 cm")
    t3 = _fact(kind="attribute", entity_type="decision", entity_name="Case",
               attribute="thickness", value="3 cm")

    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[sup, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[sup, None], [t3, None]]}

    claim_key = "attribute|decision|case|thickness"
    d = tmp_path / "ledger"
    d.mkdir()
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
    with open(d / "audit.jsonl", "w", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    # Fresh repo_root without gen/ so the real dependencies load from the tool root.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(d), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root),
    )

    assert field(result, "runs_added") == 2
    assert field(result, "observations_added") == 4
    assert field(result, "open") == 0
    assert field(result, "accepted") == 1
    assert field(result, "resolved") == 1
    assert dict(field(result, "open_by_kind")) == {}

    batches = field(result, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    key_idx = columns.index("claim_key")
    value_idx = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[key_idx] == claim_key]
    assert len(rows) == 1
    assert rows[0][value_idx] == "3 cm"

    with open(os.path.join(str(d), "audit.jsonl"), encoding="utf-8") as fh:
        events = [json.loads(line) for line in fh if line.strip()]
    assert len(events) == 2
    assert events[0]["event_id"] == "e0"
    assert events[1]["action"] == "accepted"