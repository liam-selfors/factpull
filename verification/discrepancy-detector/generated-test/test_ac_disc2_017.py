# hotdocs-criterion: sha256:67668854aaf4422e2140e3a54799bc6ac2ba1b3fd4508214d61e352f1244ba01
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# Local, spec-exact computations of fact-ledger keys (documented formulas),
# so the test needs no file-path loading at collection time.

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
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


MODEL = "m"
PROMPT = "p"

S1 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
}
S2 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "c": {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]},
}


def make_run(source_id, content_hash, started_at):
    digest = "d-" + source_id
    rid = run_id(source_id, content_hash, MODEL, PROMPT, 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PROMPT,
        "pass_no": 1,
        "output_digest": digest,
        "started_at": started_at,
    }


def make_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_obs(run, message_id, value):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


R1 = make_run("a", "ha", "2026-12-20T10:00:00Z")
R2 = make_run("b", "hb", "2026-12-20T10:00:00Z")
R3 = make_run("c", "hc", "2026-12-21T09:00:00Z")
O1 = make_obs(R1, "a1", "1000")
O2 = make_obs(R2, "b1", "2000")
CK = O1["claim_key"]

CURRENT_AB = {"a": "ha", "b": "hb"}
CURRENT_ABC = {"a": "ha", "b": "hb", "c": "hc"}

EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CK)


def event_dict(ev):
    return {k: field(ev, k) for k in EVENT_KEYS}


def make_event(action, actor, value, fingerprint, at):
    did = vc_id()
    eid = hashlib.sha256((did + "|" + action + "|" + at + "|test").encode("utf-8")).hexdigest()[:16]
    return {
        "event_id": eid,
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": actor,
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def ledger(runs, observations, events):
    return Ledger(runs=list(runs), observations=list(observations), events=list(events))


def detect(led, current, now, said):
    return discrepancy_detector.detect(led, current, now=now, said=said)


def claim_of(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == CK]
    assert len(matches) == 1
    return matches[0]


def value_conflicts(det):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CK
    ]


def events_for(det, action):
    did = vc_id()
    return [
        e for e in field(det, "new_events")
        if field(e, "discrepancy_id") == did and field(e, "action") == action
    ]


def first_step():
    led = ledger([R1, R2], [O1, O2], [])
    return detect(led, CURRENT_AB, "2026-12-20T11:00:00Z", S1)


def resolved_events():
    det = first_step()
    opened = events_for(det, "opened")
    assert len(opened) == 1
    resolved = make_event("resolved", "person:reviewer", "1000", "1000|2000", "2026-12-20T12:00:00Z")
    return [event_dict(opened[0]), resolved]


def test_initial_value_conflict_opened():
    det = first_step()
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    vc = vcs[0]
    assert field(vc, "discrepancy_id") == vc_id()
    assert field(vc, "status") == "open"
    assert list(field(vc, "values")) == ["1000", "2000"]
    opened = events_for(det, "opened")
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"


def test_resolved_stays_resolved():
    events = resolved_events()
    led = ledger([R1, R2], [O1, O2], events)
    det = detect(led, CURRENT_AB, "2026-12-20T13:00:00Z", S1)
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []


def reopened_by_newer_statement():
    events = resolved_events()
    o3 = make_obs(R3, "c1", "2500")
    led = ledger([R1, R2, R3], [O1, O2, o3], events)
    det = detect(led, CURRENT_ABC, "2026-12-21T10:00:00Z", S2)
    return det, o3, events


def test_newer_statement_reopens():
    det, o3, _ = reopened_by_newer_statement()
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    vc = vcs[0]
    assert field(vc, "status") == "open"
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500|after " + o3["observation_id"]
    assert field(claim_of(det), "current_value") == "1000"
    assert field(vc, "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    superseded = [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == "superseded" and field(d, "claim_key") == CK
    ]
    assert superseded == []


def test_newer_statement_agreeing_with_resolution_does_not_reopen():
    events = resolved_events()
    o3 = make_obs(R3, "c1", "1000")
    led = ledger([R1, R2, R3], [O1, O2, o3], events)
    det = detect(led, CURRENT_ABC, "2026-12-21T10:00:00Z", S2)
    open_vcs = [d for d in value_conflicts(det) if field(d, "status") == "open"]
    assert open_vcs == []
    assert events_for(det, "reopened") == []
    assert field(claim_of(det), "current_value") == "1000"


def test_undated_newer_value_reopens_only_by_values():
    events = resolved_events()
    o3 = make_obs(R3, "c1", "2500")
    led = ledger([R1, R2, R3], [O1, O2, o3], events)
    det = detect(led, CURRENT_ABC, "2026-12-21T10:00:00Z", S1)
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    vc = vcs[0]
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    check = field(vc, "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")


def test_second_resolution_to_newest_value_settles():
    det3, o3, events = reopened_by_newer_statement()
    reopened = events_for(det3, "reopened")
    assert len(reopened) == 1
    fp = "1000|2000|2500|after " + o3["observation_id"]
    resolved2 = make_event("resolved", "person:reviewer", "2500", fp, "2026-12-21T12:00:00Z")
    all_events = list(events) + [event_dict(reopened[0]), resolved2]
    led = ledger([R1, R2, R3], [O1, O2, o3], all_events)
    det = detect(led, CURRENT_ABC, "2026-12-21T13:00:00Z", S2)
    assert value_conflicts(det) == []
    assert events_for(det, "opened") == []
    assert events_for(det, "reopened") == []
    assert field(claim_of(det), "current_value") == "2500"