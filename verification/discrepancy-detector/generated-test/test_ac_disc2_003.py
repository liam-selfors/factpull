# hotdocs-criterion: sha256:ee31e9e1a688e3c4487402c9651e23f05b130cb3edbf03f6e371c1121a702da0
import hashlib
import json
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return h16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(confidence):
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": confidence}


def _attribute(name, value, confidence=0.9):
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


def _relationship(name, relation, target_type, target_name, confidence=0.9):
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


def _as_event_dict(ev):
    return {name: field(ev, name) for name in EVENT_FIELDS}


def _find(items, key, value):
    matches = [x for x in items if field(x, key) == value]
    assert len(matches) == 1, (key, value, items)
    return matches[0]


def _check_event(ev, did, action, at, fingerprint, actor="rule:detector", note=None, value=None):
    assert field(ev, "discrepancy_id") == did
    assert field(ev, "action") == action
    assert field(ev, "actor") == actor
    assert field(ev, "at") == at
    assert field(ev, "fingerprint") == fingerprint
    assert field(ev, "note") == note
    assert field(ev, "value") == value
    assert field(ev, "event_id") == h16(did + "|" + action + "|" + at)


def make_run(content_hash, pass_no, started_at, digest):
    rid = run_id("s", content_hash, "m", "p", pass_no, digest)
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


def make_obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    repo_root = str(tmp_path)

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r0, r1, r2]

    o0 = make_obs(r0, _attribute("Case thickness", "3 cm"))
    o1 = make_obs(r1, _attribute("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, _attribute("case thickness", "2.5 cm"))
    o3 = make_obs(r1, _entity("action_item", "Write report"))
    o4 = make_obs(r1, _attribute("Case thickness", "2 cm"))
    o5 = make_obs(r1, _relationship("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = make_obs(r2, _relationship("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = make_obs(r1, _entity("risk", "Yellow", 0.6))
    o8 = make_obs(r2, _entity("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    ck_thickness = o1["claim_key"]
    assert o2["claim_key"] == ck_thickness
    ck_report = o3["claim_key"]
    ck_lcd = o5["claim_key"]

    vc_id = h16("value_conflict|" + ck_thickness)
    un_id = h16("unstable|" + ck_report)
    sup_id = h16("superseded|" + ck_lcd)
    assert discrepancy_detector.discrepancy_id("value_conflict", ck_thickness) == vc_id

    current = {"s": "h1"}

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1, repo_root=repo_root)
    events1 = list(field(det1, "new_events"))
    assert len(events1) == 3, events1
    _check_event(events1[0], vc_id, "opened", now1, "2 cm|2.5 cm")
    assert field(events1[1], "discrepancy_id") == un_id
    assert field(events1[1], "action") == "opened"
    assert field(events1[1], "actor") == "rule:detector"
    assert field(events1[1], "at") == now1
    assert field(events1[1], "event_id") == h16(un_id + "|opened|" + now1)
    assert field(events1[2], "discrepancy_id") == sup_id
    assert field(events1[2], "action") == "accepted"
    assert field(events1[2], "actor") == "rule:detector"
    assert field(events1[2], "at") == now1
    assert field(events1[2], "event_id") == h16(sup_id + "|accepted|" + now1)

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": h16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events_ledger2 = [_as_event_dict(e) for e in events1] + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = Ledger(runs=list(runs), observations=list(observations2), events=list(events_ledger2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    vc2 = _find(field(det2, "discrepancies"), "discrepancy_id", vc_id)
    assert field(vc2, "status") == "resolved"
    claim2 = _find(field(det2, "claims"), "claim_key", ck_thickness)
    assert field(claim2, "current_value") == "2.5 cm"
    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1, events2
    _check_event(events2[0], un_id, "closed", now2, None, note="no longer observed")

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, _attribute("Case thickness", "4 cm"))
    assert o9["claim_key"] == ck_thickness
    observations3 = list(observations2) + [o9]
    events_ledger3 = list(events_ledger2) + [_as_event_dict(e) for e in events2]
    ledger3 = Ledger(runs=list(runs), observations=observations3, events=events_ledger3)
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = _find(field(det3, "discrepancies"), "discrepancy_id", vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3
    events3 = list(field(det3, "new_events"))
    reopened = [
        e for e in events3
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
    ]
    assert len(reopened) == 1, events3
    _check_event(reopened[0], vc_id, "reopened", now3, "2 cm|2.5 cm|4 cm")