# hotdocs-criterion: sha256:305491d910fac6f3b662394670f3fc481d828bb55c9bc995d1b84404ecae25ce
import hashlib
import json
import os

import ledger_pipeline


KEY = "attribute|decision|case|thickness"
ENTITY_KEY = "entity|decision|case"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def disc_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def base_fact(kind):
    return {
        "kind": kind,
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


def attr_fact(value):
    f = base_fact("attribute")
    f["entity_type"] = "decision"
    f["entity_name"] = "Case"
    f["attribute"] = "thickness"
    f["value"] = value
    return f


def entity_fact():
    f = base_fact("entity")
    f["entity_type"] = "decision"
    f["entity_name"] = "Case"
    return f


def extractions():
    t2 = attr_fact("2 cm")
    t3 = attr_fact("3 cm")
    e1 = entity_fact()
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


def write_event(ledger_dir, event):
    os.makedirs(ledger_dir, exist_ok=True)
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def first_event():
    return {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": disc_id("value_conflict", KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    }


def second_event():
    return {
        "event_id": "e1",
        "at": "2026-12-10T10:00:00Z",
        "discrepancy_id": disc_id("superseded", KEY),
        "action": "resolved",
        "actor": "person:ann",
        "note": "invoice",
        "value": "3 cm",
        "fingerprint": None,
    }


def normalize_current(cur):
    out = {}
    for k, v in dict(cur).items():
        v = list(v)
        res = v[1]
        if res is not None:
            res = dict(res)
        out[k] = [v[0], res]
    return out


def run(ledger_dir, now):
    return ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=ledger_dir, model_name="m", now=now
    )


def test_fact_claims_and_resolved_current(tmp_path):
    d = str(tmp_path / "d")
    write_event(d, first_event())
    build = run(d, "2026-12-09T11:00:00Z")
    fact_claims = [list(x) for x in field(build, "fact_claims")]
    assert fact_claims == [[ENTITY_KEY, KEY], [KEY]]
    assert normalize_current(field(build, "current")) == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }


def test_unresolved_current_matches_claim_batch(tmp_path):
    e = str(tmp_path / "e")
    os.makedirs(e)
    build = run(e, "2026-12-09T11:00:00Z")
    batches = field(build, "batches")
    claim_batch = None
    for b in batches:
        if field(b, "entity") == "claim":
            claim_batch = b
            break
    assert claim_batch is not None
    columns = list(field(claim_batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    values = [row[vi] for row in field(claim_batch, "rows") if row[ki] == KEY]
    assert len(values) == 1
    cur = normalize_current(field(build, "current"))
    assert KEY in cur
    assert cur[KEY] == [values[0], None]


def test_later_resolution_on_superseded_wins(tmp_path):
    d = str(tmp_path / "d")
    write_event(d, first_event())
    run(d, "2026-12-09T11:00:00Z")
    write_event(d, second_event())
    build = run(d, "2026-12-10T11:00:00Z")
    cur = normalize_current(field(build, "current"))
    assert cur[KEY] == ["3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}]