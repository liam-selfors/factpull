# hotdocs-criterion: sha256:34c3df44179c0fcbb8cce3e607f905e21c5e3a265b167c8cb75f5a4221542346
import hashlib
import json
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _extractions():
    t2 = _fact("attribute", "decision", "Case", "thickness", "2 cm")
    t3 = _fact("attribute", "decision", "Case", "thickness", "3 cm")
    e1 = _fact("entity", "decision", "Case")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


def _discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


KEY = "attribute|decision|case|thickness"


def _as_list(v):
    return list(v) if isinstance(v, (list, tuple)) else v


def test_ac_lpipe_010_resolved_value_and_resolution(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    d = tmp_path / "ledger_d"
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
    with open(os.path.join(str(d), "audit.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    build = ledger_pipeline.record_and_detect(
        _extractions(), {"s": "h"}, ledger_dir=str(d), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root),
    )

    fact_claims = [_as_list(x) for x in _as_list(field(build, "fact_claims"))]
    assert fact_claims == [["entity|decision|case", KEY], [KEY]]

    current = field(build, "current")
    current = {k: _as_list(v) for k, v in dict(current).items()}
    assert current == {
        KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]
    }


def test_ac_lpipe_010_empty_ledger_has_no_resolution(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    e = tmp_path / "ledger_e"
    e.mkdir()

    build = ledger_pipeline.record_and_detect(
        _extractions(), {"s": "h"}, ledger_dir=str(e), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root),
    )

    claim_batches = [b for b in field(build, "batches") if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[ki] == KEY]
    assert len(rows) == 1
    expected_value = rows[0][vi]

    current = field(build, "current")
    assert KEY in current
    assert _as_list(current[KEY]) == [expected_value, None]