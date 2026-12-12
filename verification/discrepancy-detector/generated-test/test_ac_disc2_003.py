# hotdocs-criterion: sha256:8b20b8c785d709c27daa497c1c2857c1eba2fdd0459eca420d11241fe54e7e79
import dataclasses
import hashlib
import json
import re

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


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
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value, confidence=0.9):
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
        "evidence": evidence(confidence),
    }


def entity_fact(entity_type, name, confidence=0.9):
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
        "evidence": evidence(confidence),
    }


def rel_fact(name, relation, target_type, target_name, confidence=0.9):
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
        "evidence": evidence(confidence),
    }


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


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def as_event_dict(e):
    return {name: field(e, name) for name in EVENT_FIELDS}


def find_disc(detection, did):
    matches = [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == did]
    assert len(matches) == 1, matches
    return matches[0]


def find_claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_disc2_003_status_and_audit_events():
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r0, r1, r2]

    o0 = make_obs(r0, attr_fact("Case thickness", "3 cm"))
    o1 = make_obs(r1, attr_fact("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, attr_fact("case thickness", "2.5 cm"))
    o3 = make_obs(r1, entity_fact("action_item", "Write report"))
    o4 = make_obs(r1, attr_fact("Case thickness", "2 cm"))
    o5 = make_obs(r1, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = make_obs(r2, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    o8 = make_obs(r2, entity_fact("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    ct_key = claim_key(attr_fact("Case thickness", "x"))
    ai_key = claim_key(entity_fact("action_item", "Write report"))
    rel_key = claim_key(rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))

    vc_id = sha16("value_conflict|" + ct_key)
    un_id = sha16("unstable|" + ai_key)
    sup_id = sha16("superseded|" + rel_key)
    assert discrepancy_detector.discrepancy_id("value_conflict", ct_key) == vc_id
    assert discrepancy_detector.discrepancy_id("unstable", ai_key) == un_id
    assert discrepancy_detector.discrepancy_id("superseded", rel_key) == sup_id

    current = {"s": "h1"}

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1)
    ev1 = [as_event_dict(e) for e in field(det1, "new_events")]
    assert [(e["discrepancy_id"], e["action"]) for e in ev1] == [
        (vc_id, "opened"),
        (un_id, "opened"),
        (sup_id, "accepted"),
    ]
    for e in ev1:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now1
        assert e["event_id"] == sha16(e["discrepancy_id"] + "|" + e["action"] + "|" + now1)
    assert ev1[0]["fingerprint"] == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events2 = ev1 + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = Ledger(runs=list(runs), observations=list(observations2), events=list(events2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2)

    vc2 = find_disc(det2, vc_id)
    assert field(vc2, "status") == "resolved"
    assert field(find_claim(det2, ct_key), "current_value") == "2.5 cm"

    ev2 = [as_event_dict(e) for e in field(det2, "new_events")]
    assert len(ev2) == 1, ev2
    closed = ev2[0]
    assert closed["discrepancy_id"] == un_id
    assert closed["action"] == "closed"
    assert closed["note"] == "no longer observed"
    assert closed["fingerprint"] is None
    assert closed["at"] == now2
    assert closed["event_id"] == sha16(un_id + "|closed|" + now2)

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3 = events2 + ev2
    ledger3 = Ledger(runs=list(runs), observations=list(observations3), events=list(events3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3)

    vc3 = find_disc(det3, vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    ev3 = [as_event_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in ev3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1, ev3
    assert reopened[0]["at"] == now3
    assert reopened[0]["event_id"] == sha16(vc_id + "|reopened|" + now3)