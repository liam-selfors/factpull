# hotdocs-criterion: sha256:a5c5a32d7c5f81beb3f82b24ff8c3ba987aaf7dddd4dc4e5fbcdb35f90cd997b
import hashlib
import json
import os

import ledger_pipeline


KEY_T = "attribute|decision|case|thickness"
KEY_E = "entity|decision|case"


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


def as_current(build):
    cur = field(build, "current")
    out = {}
    for k, v in dict(cur).items():
        pair = list(v)
        res = pair[1]
        if res is not None:
            res = dict(res)
        out[k] = [pair[0], res]
    return out


def first_event():
    return {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", KEY_T),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    }


def test_resolved_value_conflict_gives_resolution(tmp_path):
    d = str(tmp_path / "d")
    append_event(d, first_event())
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z"
    )
    fact_claims = [list(x) for x in field(build, "fact_claims")]
    assert fact_claims == [[KEY_E, KEY_T], [KEY_T]]
    assert as_current(build) == {
        KEY_T: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }


def test_empty_ledger_current_from_claim_batch(tmp_path):
    e = str(tmp_path / "e")
    os.makedirs(e)
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=e, model_name="m", now="2026-12-09T11:00:00Z"
    )
    batches = [b for b in field(build, "batches") if field(b, "entity") == "claim"]
    assert len(batches) == 1
    batch = batches[0]
    columns = list(field(batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    rows = [list(r) for r in field(batch, "rows") if list(r)[ki] == KEY_T]
    assert len(rows) == 1
    expected_value = rows[0][vi]
    cur = as_current(build)
    assert KEY_T in cur
    assert cur[KEY_T] == [expected_value, None]


def test_later_resolution_on_superseded_wins(tmp_path):
    d = str(tmp_path / "d")
    append_event(d, first_event())
    ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-09T11:00:00Z"
    )
    append_event(d, {
        "event_id": "e1",
        "at": "2026-12-10T10:00:00Z",
        "discrepancy_id": discrepancy_id("superseded", KEY_T),
        "action": "resolved",
        "actor": "person:ann",
        "note": "invoice",
        "value": "3 cm",
        "fingerprint": None,
    })
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m", now="2026-12-10T11:00:00Z"
    )
    cur = as_current(build)
    assert KEY_T in cur
    assert cur[KEY_T] == ["3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}]