# hotdocs-criterion: sha256:001ece93bd27417969aeb5e0171d56af656aa646f7ea36bd10b9ead22e1544e5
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
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def normalized_current(build):
    cur = field(build, "current")
    out = {}
    for k, v in cur.items():
        v = list(v)
        res = v[1]
        if res is not None:
            res = dict(res)
        out[k] = [v[0], res]
    return out


def normalized_fact_claims(build):
    return [list(x) for x in field(build, "fact_claims")]


def build(ledger_dir, repo_root, now):
    return ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=ledger_dir, model_name="m", now=now, repo_root=repo_root
    )


def test_ac_lpipe_010(tmp_path):
    repo_root = tmp_path / "root"
    repo_root.mkdir()
    repo_root = str(repo_root)

    # Case 1: resolved value_conflict gives current value and resolution.
    d = str(tmp_path / "d")
    append_event(d, {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    })
    b1 = build(d, repo_root, "2026-12-09T11:00:00Z")
    assert normalized_fact_claims(b1) == [["entity|decision|case", KEY], [KEY]]
    assert normalized_current(b1) == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }

    # Case 2: empty ledger directory, no resolution.
    e = str(tmp_path / "e")
    b2 = build(e, repo_root, "2026-12-09T11:00:00Z")
    claim_batches = [b for b in field(b2, "batches") if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[ki] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][vi]
    cur2 = normalized_current(b2)
    assert KEY in cur2
    assert cur2[KEY] == [expected_value, None]

    # Case 3: a later resolution on the superseded item wins.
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
    b3 = build(d, repo_root, "2026-12-10T11:00:00Z")
    cur3 = normalized_current(b3)
    assert KEY in cur3
    assert cur3[KEY] == ["3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}]