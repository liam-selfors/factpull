# hotdocs-criterion: sha256:d85aa77109192413b6309bd1625ddb51174dbc8791c82a3856904262d12379af
import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclass(eq=True)
class _Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _ledger_class():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        gens = [p for p in here.parents if p.name == "gen"]
        if not gens:
            return _Ledger
        base = gens[0] / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _Ledger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return getattr(existing, "Ledger", _Ledger)
        mod = load_module(str(path), "fact_ledger")
        return getattr(mod, "Ledger", _Ledger)
    except Exception:
        return _Ledger


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def did(kind, claim_key):
    return sha16(kind + "|" + claim_key)


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def make_fact(kind, entity_type, entity_name, attribute=None, value=None, value_type=None,
              target_type=None, target_name=None, relation=None, confidence=0.9):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {"source_id": "s", "location": None, "quote": "q", "confidence": confidence},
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


def event_to_dict(ev):
    keys = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    return {k: field(ev, k) for k in keys}


def by_kind(detection, kind):
    found = [d for d in field(detection, "discrepancies") if field(d, "kind") == kind]
    assert len(found) == 1, (kind, field(detection, "discrepancies"))
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    Ledger = _ledger_class()

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r0, r1, r2]

    def attr(name, value):
        return make_fact("attribute", "decision", name, attribute="value", value=value, value_type="string")

    rel = make_fact("relationship", "decision", "Remove LCD", target_type="decision",
                    target_name="Basic LCD", relation="supersedes")
    risk = make_fact("entity", "risk", "Yellow", confidence=0.6)

    o0 = make_obs(r0, attr("Case thickness", "3 cm"))
    o1 = make_obs(r1, attr("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, attr("case thickness", "2.5 cm"))
    o3 = make_obs(r1, make_fact("entity", "action_item", "Write report"))
    o4 = make_obs(r1, attr("Case thickness", "2 cm"))
    o5 = make_obs(r1, rel)
    o6 = make_obs(r2, rel)
    o7 = make_obs(r1, risk)
    o8 = make_obs(r2, risk)
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    key_case = o1["claim_key"]
    key_report = o3["claim_key"]
    key_rel = o5["claim_key"]
    vc_id = did("value_conflict", key_case)
    un_id = did("unstable", key_report)
    sup_id = did("superseded", key_rel)

    current = {"s": "h1"}

    # Stage 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger, current, now=now1)
    ev1 = [event_to_dict(e) for e in field(det1, "new_events")]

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

    # Stage 2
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
    now2 = "2026-12-09T13:00:00Z"
    ledger2 = Ledger(runs=list(runs), observations=list(observations2), events=list(events2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2)

    vc2 = by_kind(det2, "value_conflict")
    assert field(vc2, "discrepancy_id") == vc_id
    assert field(vc2, "status") == "resolved"
    case_claims = [c for c in field(det2, "claims") if field(c, "claim_key") == key_case]
    assert len(case_claims) == 1
    assert field(case_claims[0], "current_value") == "2.5 cm"

    ev2 = [event_to_dict(e) for e in field(det2, "new_events")]
    assert len(ev2) == 1
    closed = ev2[0]
    assert closed["action"] == "closed"
    assert closed["discrepancy_id"] == un_id
    assert closed["note"] == "no longer observed"
    assert closed["fingerprint"] is None
    assert closed["at"] == now2
    assert closed["event_id"] == sha16(un_id + "|closed|" + now2)

    # Stage 3
    o9 = make_obs(r2, attr("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3 = events2 + ev2
    now3 = "2026-12-09T14:00:00Z"
    ledger3 = Ledger(runs=list(runs), observations=list(observations3), events=list(events3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3)

    vc3 = by_kind(det3, "value_conflict")
    assert field(vc3, "discrepancy_id") == vc_id
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    ev3 = [event_to_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in ev3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1
    assert reopened[0]["at"] == now3
    assert reopened[0]["actor"] == "rule:detector"
    assert reopened[0]["fingerprint"] == "2 cm|2.5 cm|4 cm"
    assert reopened[0]["event_id"] == sha16(vc_id + "|reopened|" + now3)