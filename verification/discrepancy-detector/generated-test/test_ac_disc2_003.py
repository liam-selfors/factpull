# hotdocs-criterion: sha256:85bfcbba73fefb0a1e596a6340a8a5467b1ba1da682f2a545e1b43f99447fb34
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def h16(text):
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
        parts = [
            "attribute",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["attribute"]),
        ]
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


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value):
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
        "evidence": evidence(),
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


def rel_fact():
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
        "evidence": evidence(),
    }


def make_run(content_hash, pass_no, digest, started_at):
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


def event_to_dict(e):
    return {
        k: field(e, k)
        for k in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def find_disc(detection, kind, key):
    found = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == key
    ]
    assert len(found) == 1, (kind, key, field(detection, "discrepancies"))
    return found[0]


def find_claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, (key, field(detection, "claims"))
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    r0 = make_run("h0", 1, "d0", "2026-12-01T10:00:00Z")
    r1 = make_run("h1", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = make_run("h1", 2, "d2", "2026-12-09T10:00:01Z")
    runs = [r0, r1, r2]

    o0 = make_obs(r0, attr_fact("Case thickness", "3 cm"))
    o1 = make_obs(r1, attr_fact("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, attr_fact("case thickness", "2.5 cm"))
    o3 = make_obs(r1, entity_fact("action_item", "Write report"))
    o4 = make_obs(r1, attr_fact("Case thickness", "2 cm"))
    o5 = make_obs(r1, rel_fact())
    o6 = make_obs(r2, rel_fact())
    o7 = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    o8 = make_obs(r2, entity_fact("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}

    ct_key = o1["claim_key"]
    wr_key = o3["claim_key"]
    rel_key = o5["claim_key"]
    vc_id = h16("value_conflict|" + ct_key)
    un_id = h16("unstable|" + wr_key)
    sup_id = h16("superseded|" + rel_key)

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1)
    events1 = list(field(det1, "new_events"))
    got1 = [(field(e, "discrepancy_id"), field(e, "action")) for e in events1]
    assert got1 == [(vc_id, "opened"), (un_id, "opened"), (sup_id, "accepted")]
    for e in events1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == h16(
            field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1
        )
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": h16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events_ledger = [event_to_dict(e) for e in events1] + [resolved]
    obs2 = [o for o in observations if o is not o3]
    ledger2 = Ledger(runs=list(runs), observations=list(obs2), events=list(events_ledger))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2)
    vc2 = find_disc(det2, "value_conflict", ct_key)
    assert field(vc2, "status") == "resolved"
    assert field(find_claim(det2, ct_key), "current_value") == "2.5 cm"
    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1
    closed = events2[0]
    assert field(closed, "action") == "closed"
    assert field(closed, "discrepancy_id") == un_id
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    obs3 = obs2 + [o9]
    events_ledger3 = events_ledger + [event_to_dict(e) for e in events2]
    ledger3 = Ledger(runs=list(runs), observations=list(obs3), events=list(events_ledger3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3)
    vc3 = find_disc(det3, "value_conflict", ct_key)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3
    reopened = [
        e for e in field(det3, "new_events")
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
    ]
    assert len(reopened) == 1