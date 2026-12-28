# hotdocs-criterion: sha256:96225ace0be5e19d12475cccdb64db342b86e28bc24397279adcbaeca7973834
import hashlib
import json
import os

import ledger_pipeline


KEY = "attribute|decision|case|thickness"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def fact(kind, entity_type, entity_name, attribute=None, value=None):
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
        "evidence": evidence(),
    }


def extractions():
    t2 = fact("attribute", "decision", "Case", "thickness", "2 cm")
    t3 = fact("attribute", "decision", "Case", "thickness", "3 cm")
    e1 = fact("entity", "decision", "Case")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


def append_event(ledger_dir, event):
    os.makedirs(ledger_dir, exist_ok=True)
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def first_event():
    return {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    }


def normalize_current_entry(entry):
    entry = list(entry)
    return entry


def test_fact_claims_and_resolved_current(tmp_path):
    d = str(tmp_path / "d")
    append_event(d, first_event())
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z"
    )
    fact_claims = [list(x) for x in field(build, "fact_claims")]
    assert fact_claims == [["entity|decision|case", KEY], [KEY]]
    current = {k: normalize_current_entry(v) for k, v in dict(field(build, "current")).items()}
    assert current == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }


def test_empty_ledger_current_matches_claim_batch(tmp_path):
    e = str(tmp_path / "e")
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=e, model_name="m", now="2026-12-09T11:00:00Z"
    )
    claim_batch = None
    for batch in field(build, "batches"):
        if field(batch, "entity") == "claim":
            claim_batch = batch
            break
    assert claim_batch is not None
    columns = list(field(claim_batch, "columns"))
    key_i = columns.index("claim_key")
    value_i = columns.index("current_value")
    rows = [list(r) for r in field(claim_batch, "rows") if r[key_i] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][value_i]
    current = dict(field(build, "current"))
    assert KEY in current
    assert list(current[KEY]) == [expected_value, None]


def test_later_resolution_on_superseded_wins(tmp_path):
    d = str(tmp_path / "d")
    append_event(d, first_event())
    ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z"
    )
    append_event(d, {
        "event_id": "e1",
        "at": "2026-12-10T10:00:00Z",
        "discrepancy_id": discrepancy_id("superseded", KEY),
        "action": "resolved",
        "actor": "person:ann",
        "note": "invoice",
        "value": "3 cm",
        "fingerprint": None,
    })
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-10T11:00:00Z"
    )
    current = dict(field(build, "current"))
    assert KEY in current
    assert list(current[KEY]) == [
        "3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}
    ]