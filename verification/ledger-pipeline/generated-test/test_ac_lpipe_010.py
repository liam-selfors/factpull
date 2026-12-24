# hotdocs-criterion: sha256:6adc0da1a75ba8f08d3fc1ea26b2d8518be5d5141a1c8832ae93cb496e497368
import copy
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KEY = "attribute|decision|case|thickness"


def evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def base_fact():
    return {
        "kind": None,
        "entity_type": None,
        "entity_name": None,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def make_extractions():
    t2 = base_fact()
    t2.update({"kind": "attribute", "entity_type": "decision", "entity_name": "Case",
               "attribute": "thickness", "value": "2 cm"})
    t3 = base_fact()
    t3.update({"kind": "attribute", "entity_type": "decision", "entity_name": "Case",
               "attribute": "thickness", "value": "3 cm"})
    e1 = base_fact()
    e1.update({"kind": "entity", "entity_type": "decision", "entity_name": "Case"})
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p",
          "facts": [[copy.deepcopy(e1), None], [copy.deepcopy(t2), None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p",
          "facts": [[copy.deepcopy(t3), None]]}
    return [x1, x2]


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def as_list(v):
    return [as_list(x) for x in v] if isinstance(v, (list, tuple)) else v


def test_ac_lpipe_010_resolution_carried_in_current(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    event = {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    }
    with open(d / "audit.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    build = ledger_pipeline.record_and_detect(
        make_extractions(), {"s": "h"}, ledger_dir=str(d), model_name="m",
        now="2026-12-09T11:00:00Z")

    fact_claims = as_list(field(build, "fact_claims"))
    assert fact_claims == [["entity|decision|case", KEY], [KEY]]

    current = field(build, "current")
    normalized = {k: as_list(v) for k, v in dict(current).items()}
    assert normalized == {KEY: ["2.5 cm", {"actor": "person:reviewer",
                                           "at": "2026-12-09T10:00:00Z",
                                           "note": "checked"}]}


def test_ac_lpipe_010_empty_ledger_current_matches_claim_batch(tmp_path):
    e = tmp_path / "e"

    build = ledger_pipeline.record_and_detect(
        make_extractions(), {"s": "h"}, ledger_dir=str(e), model_name="m",
        now="2026-12-09T11:00:00Z")

    batches = field(build, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    key_i = columns.index("claim_key")
    value_i = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[key_i] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][value_i]

    current = dict(field(build, "current"))
    assert KEY in current
    assert as_list(current[KEY]) == [expected_value, None]