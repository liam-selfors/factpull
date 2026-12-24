# hotdocs-criterion: sha256:51449cacda94317ba2ee38977735c5dbbef470e93a40392954e5b836371758f2
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def _entity(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(confidence),
    }


def _rel():
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": _evidence(),
    }


def _run(fl, content_hash, pass_no, digest, started_at):
    rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(fl, run, fact):
    rid = run["run_id"]
    return {
        "observation_id": fl.observation_id(rid, fact),
        "run_id": rid,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _find(items, key_name, key_value):
    found = [x for x in items if field(x, key_name) == key_value]
    assert len(found) == 1, (key_name, key_value, items)
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    fl = _load_fact_ledger()
    repo_root = str(_tool_root())

    r0 = _run(fl, "h0", 1, "d0", "2026-12-01T10:00:00Z")
    r1 = _run(fl, "h1", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = _run(fl, "h1", 2, "d2", "2026-12-09T10:00:01Z")
    runs = [r1, r2, r0]

    o0 = _obs(fl, r0, _attr("Case thickness", "3 cm"))
    o1 = _obs(fl, r1, _attr("Case thickness", "2.5 cm"))
    o2 = _obs(fl, r2, _attr("case thickness", "2.5 cm"))
    o3 = _obs(fl, r1, _entity("action_item", "Write report"))
    o4 = _obs(fl, r1, _attr("Case thickness", "2 cm"))
    o5 = _obs(fl, r1, _rel())
    o6 = _obs(fl, r2, _rel())
    o7 = _obs(fl, r1, _entity("risk", "Yellow", 0.6))
    o8 = _obs(fl, r2, _entity("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}

    vc_key = fl.claim_key(_attr("Case thickness", "x"))
    unstable_key = fl.claim_key(_entity("action_item", "Write report"))
    rel_key = fl.claim_key(_rel())
    vc_id = _sha16("value_conflict|" + vc_key)
    unstable_id = _sha16("unstable|" + unstable_key)
    sup_id = _sha16("superseded|" + rel_key)

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1, repo_root=repo_root)
    events1 = list(field(det1, "new_events"))

    expected = [(vc_id, "opened"), (unstable_id, "opened"), (sup_id, "accepted")]
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in events1] == expected
    for e in events1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == _sha16(
            field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1
        )
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    def as_dict(e):
        if isinstance(e, dict):
            return dict(e)
        return {
            k: getattr(e, k)
            for k in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
        }

    events = [as_dict(e) for e in events1]
    resolved_at = "2026-12-09T12:00:00Z"
    events.append({
        "event_id": _sha16(vc_id + "|resolved|" + resolved_at),
        "at": resolved_at,
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    })
    observations2 = [o for o in observations if o is not o3]

    now2 = "2026-12-09T13:00:00Z"
    ledger2 = fl.Ledger(runs=list(runs), observations=list(observations2), events=list(events))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    vc2 = _find(field(det2, "discrepancies"), "discrepancy_id", vc_id)
    assert field(vc2, "status") == "resolved"
    claim2 = _find(field(det2, "claims"), "claim_key", vc_key)
    assert field(claim2, "current_value") == "2.5 cm"

    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1
    closed = events2[0]
    assert field(closed, "action") == "closed"
    assert field(closed, "discrepancy_id") == unstable_id
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None

    # Step 3
    events += [as_dict(e) for e in events2]
    o9 = _obs(fl, r2, _attr("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]

    now3 = "2026-12-09T14:00:00Z"
    ledger3 = fl.Ledger(runs=list(runs), observations=list(observations3), events=list(events))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = _find(field(det3, "discrepancies"), "discrepancy_id", vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    events3 = list(field(det3, "new_events"))
    assert any(
        field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
        for e in events3
    ), events3