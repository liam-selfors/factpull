# hotdocs-criterion: sha256:b3ce129576ae9914e68d482f8ce30e8d25209b8b5daca6d29b5246ea311b1741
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


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _h16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


MODEL = "m"
PROMPT = "p"


def make_run(source_id, content_hash, started_at):
    rid = run_id(source_id, content_hash, MODEL, PROMPT, 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PROMPT,
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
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
            "location": {"start": 0, "end": 1},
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

S1 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
}
S2 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "c": {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]},
}
CUR2 = {"a": "ha", "b": "hb"}
CUR3 = {"a": "ha", "b": "hb", "c": "hc"}


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CK)


def ledger(runs, observations, events):
    return Ledger(runs=list(runs), observations=list(observations), events=list(events))


def detect(led, current, now, said):
    return discrepancy_detector.detect(led, current, now=now, said=said)


def claim_of(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == CK]
    assert len(matches) == 1
    return matches[0]


def discs(det, kind):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == CK and field(d, "kind") == kind
    ]


def vc_events(det, action=None):
    vid = vc_id()
    return [
        e for e in field(det, "new_events")
        if field(e, "discrepancy_id") == vid and (action is None or field(e, "action") == action)
    ]


def as_event(e):
    return {
        "event_id": field(e, "event_id"),
        "at": field(e, "at"),
        "discrepancy_id": field(e, "discrepancy_id"),
        "action": field(e, "action"),
        "actor": field(e, "actor"),
        "note": field(e, "note"),
        "value": field(e, "value"),
        "fingerprint": field(e, "fingerprint"),
    }


def resolved_event(value, fingerprint, at):
    vid = vc_id()
    return {
        "event_id": _h16(vid + "|resolved|" + at),
        "at": at,
        "discrepancy_id": vid,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def resolved_ledger_events():
    det = detect(ledger([R1, R2], [O1, O2], []), CUR2, "2026-12-20T11:00:00Z", S1)
    opened = vc_events(det, "opened")
    assert len(opened) == 1
    return [as_event(opened[0]), resolved_event("1000", "1000|2000", "2026-12-20T12:00:00Z")]


def test_step1_opens_value_conflict():
    det = detect(ledger([R1, R2], [O1, O2], []), CUR2, "2026-12-20T11:00:00Z", S1)
    vcs = discs(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "discrepancy_id") == vc_id()
    opened = vc_events(det, "opened")
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"


def test_step2_resolved_stands():
    events = resolved_ledger_events()
    det = detect(ledger([R1, R2], [O1, O2], events), CUR2, "2026-12-20T13:00:00Z", S1)
    vcs = discs(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []


def _reopened_by_newer():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "2500")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S2)
    return events, o3, det


def test_step3_reopened_by_newer_statement():
    _events, o3, det = _reopened_by_newer()
    vcs = discs(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    reopened = vc_events(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500|after " + o3["observation_id"]
    assert field(claim_of(det), "current_value") == "1000"
    assert field(vcs[0], "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert discs(det, "superseded") == []


def test_step4_agreeing_newer_statement_does_not_reopen():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "1000")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S2)
    assert [d for d in discs(det, "value_conflict") if field(d, "status") == "open"] == []
    assert vc_events(det, "reopened") == []
    assert field(claim_of(det), "current_value") == "1000"


def test_step5_undated_newer_reopens_only_by_values():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "2500")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S1)
    reopened = vc_events(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    vcs = discs(det, "value_conflict")
    assert len(vcs) == 1
    check = field(vcs[0], "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")


def test_step6_second_resolution_agrees_with_newest():
    events, o3, det = _reopened_by_newer()
    reopened = vc_events(det, "reopened")
    assert len(reopened) == 1
    fp = "1000|2000|2500|after " + o3["observation_id"]
    events2 = events + [
        as_event(reopened[0]),
        resolved_event("2500", fp, "2026-12-21T12:00:00Z"),
    ]
    det2 = detect(ledger([R1, R2, R3], [O1, O2, o3], events2), CUR3, "2026-12-21T13:00:00Z", S2)
    assert discs(det2, "value_conflict") == []
    assert vc_events(det2, "opened") == []
    assert vc_events(det2, "reopened") == []
    assert field(claim_of(det2), "current_value") == "2500"