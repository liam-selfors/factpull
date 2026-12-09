# hotdocs-criterion: sha256:076660ba26c60d15bd6d9592b25c9622a6076e0b3367e5ecdc4ab0ef2435a1b9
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
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _fact_ledger():
    base = _tool_root() / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _disc_id(kind, key):
    return _h16(kind + "|" + key)


def _event_id(did, action, now):
    return _h16(did + "|" + action + "|" + now)


def _evidence(confidence):
    return {
        "source_id": "s",
        "location": {"start": 0, "end": 1},
        "quote": "q",
        "confidence": confidence,
    }


def _attr(name, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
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


def _rel(name, relation, target_type, target_name, confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(confidence),
    }


def _run(fl, content_hash, pass_no, started_at):
    rid = fl.run_id("s", content_hash, "m", "p", pass_no, "d" + str(pass_no) + content_hash)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + str(pass_no) + content_hash,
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


def _as_event_dict(ev):
    return {name: field(ev, name) for name in EVENT_FIELDS}


def _disc_by_id(detection, did):
    found = [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == did]
    assert len(found) == 1, found
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    fl = _fact_ledger()
    repo_root = str(_tool_root())

    r1 = _run(fl, "h1", 1, "2026-12-09T10:00:00Z")
    r2 = _run(fl, "h1", 2, "2026-12-09T10:00:01Z")
    r0 = _run(fl, "h0", 1, "2026-12-01T10:00:00Z")
    runs = [r1, r2, r0]

    o0 = _obs(fl, r0, _attr("Case thickness", "3 cm"))
    o1 = _obs(fl, r1, _attr("Case thickness", "2.5 cm"))
    o2 = _obs(fl, r2, _attr("case thickness", "2.5 cm"))
    o3 = _obs(fl, r1, _entity("action_item", "Write report"))
    o4 = _obs(fl, r1, _attr("Case thickness", "2 cm"))
    o5 = _obs(fl, r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = _obs(fl, r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = _obs(fl, r1, _entity("risk", "Yellow", 0.6))
    o8 = _obs(fl, r2, _entity("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}

    vc_id = _disc_id("value_conflict", o1["claim_key"])
    un_id = _disc_id("unstable", o3["claim_key"])
    sup_id = _disc_id("superseded", o5["claim_key"])

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1, repo_root=repo_root)
    events1 = field(det1, "new_events")

    expected = [(vc_id, "opened"), (un_id, "opened"), (sup_id, "accepted")]
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in events1] == expected
    for ev, (did, action) in zip(events1, expected):
        assert field(ev, "actor") == "rule:detector"
        assert field(ev, "at") == now1
        assert field(ev, "event_id") == _event_id(did, action, now1)
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": _h16("manual-resolve"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events_so_far = [_as_event_dict(e) for e in events1] + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = fl.Ledger(runs=list(runs), observations=list(observations2), events=list(events_so_far))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    vc2 = _disc_by_id(det2, vc_id)
    assert field(vc2, "status") == "resolved"
    ct_claims = [c for c in field(det2, "claims") if field(c, "claim_key") == o1["claim_key"]]
    assert len(ct_claims) == 1
    assert field(ct_claims[0], "current_value") == "2.5 cm"

    events2 = field(det2, "new_events")
    assert len(events2) == 1, events2
    closed = events2[0]
    assert field(closed, "discrepancy_id") == un_id
    assert field(closed, "action") == "closed"
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None
    assert field(closed, "at") == now2
    assert field(closed, "event_id") == _event_id(un_id, "closed", now2)

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = _obs(fl, r2, _attr("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events_so_far3 = events_so_far + [_as_event_dict(e) for e in events2]
    ledger3 = fl.Ledger(runs=list(runs), observations=list(observations3), events=list(events_so_far3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = _disc_by_id(det3, vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    reopened = [
        e for e in field(det3, "new_events")
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
    ]
    assert len(reopened) == 1
    assert field(reopened[0], "at") == now3
    assert field(reopened[0], "event_id") == _event_id(vc_id, "reopened", now3)
    assert field(reopened[0], "fingerprint") == "2 cm|2.5 cm|4 cm"