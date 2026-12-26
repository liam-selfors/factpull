# hotdocs-criterion: sha256:fc8ce096f226fb92c5c9e3d3d30a66e69f08fbbdaa56fa9a3ac1dd138ee9b3f2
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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                     _normalize(fact["attribute"])])


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                            ensure_ascii=False))


MODEL = "m"
PV = "p"


def make_run(source_id, content_hash, started_at):
    rid = _run_id(source_id, content_hash, MODEL, PV, 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PV,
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


def make_obs(run, value, message_id):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


R1 = make_run("a", "ha", "2026-12-20T10:00:00Z")
R2 = make_run("b", "hb", "2026-12-20T10:00:00Z")
R3 = make_run("c", "hc", "2026-12-21T09:00:00Z")
O1 = make_obs(R1, "1000", "a1")
O2 = make_obs(R2, "2000", "b1")
CK = O1["claim_key"]

S1 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
}
S2 = dict(S1)
S2["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}

CUR2 = {"a": "ha", "b": "hb"}
CUR3 = {"a": "ha", "b": "hb", "c": "hc"}


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CK)


def event_dict(ev):
    return {k: field(ev, k) for k in
            ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")}


def resolved_event(value, fingerprint, at):
    did = vc_id()
    return {
        "event_id": _sha16(did + "|resolved|" + at),
        "at": at,
        "discrepancy_id": did,
        "action": "resolved",
        "actor": "person:reviewer",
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


def vcs(det):
    return [d for d in field(det, "discrepancies")
            if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CK]


def events_for(det, action):
    did = vc_id()
    return [e for e in field(det, "new_events")
            if field(e, "discrepancy_id") == did and field(e, "action") == action]


def base_events():
    det = detect(ledger([R1, R2], [O1, O2], []), CUR2, "2026-12-20T11:00:00Z", S1)
    opened = events_for(det, "opened")
    assert len(opened) == 1
    return [event_dict(opened[0]),
            resolved_event("1000", "1000|2000", "2026-12-20T12:00:00Z")]


def test_ac_disc2_017_resolution_reopened_by_newer_statement():
    # Step 1: opened
    det = detect(ledger([R1, R2], [O1, O2], []), CUR2, "2026-12-20T11:00:00Z", S1)
    v = vcs(det)
    assert len(v) == 1
    assert field(v[0], "status") == "open"
    assert field(v[0], "discrepancy_id") == vc_id()
    opened = events_for(det, "opened")
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"

    events = [event_dict(opened[0]),
              resolved_event("1000", "1000|2000", "2026-12-20T12:00:00Z")]

    # Step 2: resolved
    det = detect(ledger([R1, R2], [O1, O2], events), CUR2, "2026-12-20T13:00:00Z", S1)
    v = vcs(det)
    assert len(v) == 1
    assert field(v[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []

    # Step 3: newer dated statement reopens
    o3 = make_obs(R3, "2500", "c1")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S2)
    v = vcs(det)
    assert len(v) == 1
    assert field(v[0], "status") == "open"
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    expected_fp = "1000|2000|2500|after " + o3["observation_id"]
    assert field(reopened[0], "fingerprint") == expected_fp
    assert field(claim_of(det), "current_value") == "1000"
    assert field(v[0], "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500.")
    assert not [d for d in field(det, "discrepancies")
                if field(d, "kind") == "superseded" and field(d, "claim_key") == CK]

    # Last step: re-resolved to 2500
    events6 = events + [event_dict(reopened[0]),
                        resolved_event("2500", expected_fp, "2026-12-21T12:00:00Z")]
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events6), CUR3, "2026-12-21T13:00:00Z", S2)
    assert vcs(det) == []
    assert events_for(det, "opened") == []
    assert events_for(det, "reopened") == []
    assert field(claim_of(det), "current_value") == "2500"


def test_ac_disc2_017_newer_statement_agreeing_with_resolution():
    events = base_events()
    o3 = make_obs(R3, "1000", "c1")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S2)
    assert not [d for d in vcs(det) if field(d, "status") == "open"]
    assert [e for e in field(det, "new_events") if field(e, "action") == "reopened"] == []
    assert field(claim_of(det), "current_value") == "1000"


def test_ac_disc2_017_undated_new_value_reopens_by_values_only():
    events = base_events()
    o3 = make_obs(R3, "2500", "c1")
    det = detect(ledger([R1, R2, R3], [O1, O2, o3], events), CUR3, "2026-12-21T10:00:00Z", S1)
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    v = vcs(det)
    assert len(v) == 1
    check = field(v[0], "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")