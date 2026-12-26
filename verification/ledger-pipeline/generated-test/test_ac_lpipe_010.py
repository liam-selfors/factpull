# hotdocs-criterion: sha256:9f04a612b9dee9397e38f1745034f91accde838bd8bbc973850f0c044d2e5ac7
import hashlib
import json
import os

import ledger_pipeline


KEY = "attribute|decision|case|thickness"
ENTITY_KEY = "entity|decision|case"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def evidence():
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def fact(kind, attribute=None, value=None):
    return {
        "kind": kind,
        "entity_type": "decision",
        "entity_name": "Case",
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def extractions():
    t2 = fact("attribute", "thickness", "2 cm")
    t3 = fact("attribute", "thickness", "3 cm")
    e1 = fact("entity")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


def append_event(ledger_dir, event):
    os.makedirs(ledger_dir, exist_ok=True)
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def norm_current(current):
    return {k: list(v) for k, v in dict(current).items()}


def build(ledger_dir, now, repo_root):
    return ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=ledger_dir, model_name="m", now=now,
        repo_root=repo_root,
    )


def test_fact_claims_and_resolved_current(tmp_path):
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)
    d = str(tmp_path / "ledger_d")
    append_event(d, {
        "event_id": "e0", "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", KEY),
        "action": "resolved", "actor": "person:reviewer", "note": "checked",
        "value": "2.5 cm", "fingerprint": "2 cm|3 cm",
    })

    result = build(d, "2026-12-09T11:00:00Z", repo_root)

    fact_claims = [list(x) for x in field(result, "fact_claims")]
    assert fact_claims == [[ENTITY_KEY, KEY], [KEY]]
    assert norm_current(field(result, "current")) == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }

    # Third case: a later resolution made on the superseded item wins.
    append_event(d, {
        "event_id": "e1", "at": "2026-12-10T10:00:00Z",
        "discrepancy_id": discrepancy_id("superseded", KEY),
        "action": "resolved", "actor": "person:ann", "note": "invoice",
        "value": "3 cm", "fingerprint": None,
    })

    result3 = build(d, "2026-12-10T11:00:00Z", repo_root)
    current3 = norm_current(field(result3, "current"))
    assert KEY in current3
    assert current3[KEY] == [
        "3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}
    ]


def test_current_without_resolution_matches_claim_batch(tmp_path):
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)
    e = str(tmp_path / "ledger_e")
    os.makedirs(e, exist_ok=True)

    result = build(e, "2026-12-09T11:00:00Z", repo_root)

    claim_batches = [b for b in field(result, "batches") if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    key_i = columns.index("claim_key")
    value_i = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[key_i] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][value_i]

    current = norm_current(field(result, "current"))
    assert KEY in current
    assert current[KEY] == [expected_value, None]