# hotdocs-criterion: sha256:94121144dd2ac0af2d24bee26a7bf7d310b19220b4b98ffa62d64f056f9355f6
import hashlib
import importlib.util
import os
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "fact_ledger")


def _h16(text):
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


def _run(fl, content_hash, pass_no, started_at, digest):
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
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def _event_dict(ev):
    return {k: field(ev, k) for k in EVENT_FIELDS}


def _find(items, **kw):
    for it in items:
        if all(field(it, k) == v for k, v in kw.items()):
            return it
    raise AssertionError("no item matching " + repr(kw))


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    fl = _fact_ledger()
    repo_root = str(tmp_path)

    r1 = _run(fl, "h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run(fl, "h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = _run(fl, "h0", 1, "2026-12-01T10:00:00Z", "d0")

    o0 = _obs(fl, r0, _attr("Case thickness", "3 cm"))
    o1 = _obs(fl, r1, _attr("Case thickness", "2.5 cm"))
    o2 = _obs(fl, r2, _attr("case thickness", "2.5 cm"))
    o3 = _obs(fl, r1, _entity("action_item", "Write report"))
    o4 = _obs(fl, r1, _attr("Case thickness", "2 cm"))
    o5 = _obs(fl, r1, _rel())
    o6 = _obs(fl, r2, _rel())
    o7 = _obs(fl, r1, _entity("risk", "Yellow", 0.6))
    o8 = _obs(fl, r2, _entity("risk", "Yellow", 0.6))

    runs = [r1, r2, r0]
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]
    current = {"s": "h1"}

    attr_key = fl.claim_key(_attr("Case thickness", "x"))
    unstable_key = fl.claim_key(_entity("action_item", "Write report"))
    rel_key = fl.claim_key(_rel())
    vc_id = _h16("value_conflict|" + attr_key)
    un_id = _h16("unstable|" + unstable_key)
    sup_id = _h16("superseded|" + rel_key)

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    det = discrepancy_detector.detect(ledger, current, now=now1, repo_root=repo_root)
    evs = [_event_dict(e) for e in field(det, "new_events")]
    assert [(e["discrepancy_id"], e["action"]) for e in evs] == [
        (vc_id, "opened"),
        (un_id, "opened"),
        (sup_id, "accepted"),
    ]
    for e in evs:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now1
        assert e["event_id"] == _h16(e["discrepancy_id"] + "|" + e["action"] + "|" + now1)
    assert evs[0]["fingerprint"] == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": _h16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events = evs + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = fl.Ledger(runs=list(runs), observations=list(observations2), events=list(events))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)
    vc2 = _find(field(det2, "discrepancies"), discrepancy_id=vc_id)
    assert field(vc2, "status") == "resolved"
    claim2 = _find(field(det2, "claims"), claim_key=attr_key)
    assert field(claim2, "current_value") == "2.5 cm"
    evs2 = [_event_dict(e) for e in field(det2, "new_events")]
    assert len(evs2) == 1
    assert evs2[0]["discrepancy_id"] == un_id
    assert evs2[0]["action"] == "closed"
    assert evs2[0]["note"] == "no longer observed"
    assert evs2[0]["fingerprint"] is None
    assert evs2[0]["at"] == now2
    assert evs2[0]["event_id"] == _h16(un_id + "|closed|" + now2)

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = _obs(fl, r2, _attr("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3 = events + evs2
    ledger3 = fl.Ledger(runs=list(runs), observations=list(observations3), events=list(events3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)
    vc3 = _find(field(det3, "discrepancies"), discrepancy_id=vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3
    evs3 = [_event_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in evs3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1
    assert reopened[0]["actor"] == "rule:detector"
    assert reopened[0]["at"] == now3
    assert reopened[0]["event_id"] == _h16(vc_id + "|reopened|" + now3)
    assert reopened[0]["fingerprint"] == "2 cm|2.5 cm|4 cm"