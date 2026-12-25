# hotdocs-criterion: sha256:3530aa3e9a99a87dec8ff5100e690363fa64142caf6017db92271f99390eb43d
import hashlib
import json
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, entity_name, attribute=None, value=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def _extractions():
    t2 = _fact("attribute", "decision", "Case", "thickness", "2 cm")
    t3 = _fact("attribute", "decision", "Case", "thickness", "3 cm")
    e1 = _fact("entity", "decision", "Case")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


KEY = "attribute|decision|case|thickness"


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def _norm_current(cur):
    return {k: [v[0], v[1]] for k, v in dict(cur).items()}


def test_fact_claims_and_resolved_current(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    d = tmp_path / "d"
    d.mkdir()
    event = {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": _discrepancy_id("value_conflict", KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    }
    with open(os.path.join(str(d), "audit.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    build = ledger_pipeline.record_and_detect(
        _extractions(), {"s": "h"}, ledger_dir=str(d), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(root),
    )
    fact_claims = [list(x) for x in field(build, "fact_claims")]
    assert fact_claims == [["entity|decision|case", KEY], [KEY]]
    assert _norm_current(field(build, "current")) == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }


def test_current_without_resolution(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    e = tmp_path / "e"
    e.mkdir()
    build = ledger_pipeline.record_and_detect(
        _extractions(), {"s": "h"}, ledger_dir=str(e), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(root),
    )
    claim_batch = None
    for b in field(build, "batches"):
        if field(b, "entity") == "claim":
            claim_batch = b
            break
    assert claim_batch is not None
    columns = list(field(claim_batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    rows = [r for r in field(claim_batch, "rows") if r[ki] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][vi]

    current = _norm_current(field(build, "current"))
    assert KEY in current
    assert current[KEY] == [expected_value, None]