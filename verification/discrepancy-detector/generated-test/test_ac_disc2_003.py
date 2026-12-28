# hotdocs-criterion: sha256:381049e01e139c3c9516f470e71b6b612d408fb6f5f02a6a4be4940d1d3dc9df
"""AC-DISC2-003: detect sets each discrepancy's status and returns new audit events."""

import copy
import dataclasses
import hashlib
import importlib.util
import json
import sys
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


def _find_gen():
    for p in Path(discrepancy_detector.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


GEN = _find_gen()
REPO_ROOT = str(GEN.parent) if GEN is not None else "."


def _load_fact_ledger():
    if GEN is None:
        return None
    base = GEN / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


FACT_LEDGER = _load_fact_ledger()


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _local_claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def claim_key(fact):
    if FACT_LEDGER is not None:
        return FACT_LEDGER.claim_key(fact)
    return _local_claim_key(fact)


@dataclasses.dataclass(eq=True)
class _StandInLedger:
    runs: list
    observations: list
    events: list


def make_ledger(runs, observations, events):
    if FACT_LEDGER is not None and hasattr(FACT_LEDGER, "Ledger"):
        return FACT_LEDGER.Ledger(runs=runs, observations=observations, events=events)
    return _StandInLedger(runs=runs, observations=observations, events=events)


def h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return h16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def did(kind, key):
    return h16(kind + "|" + key)


def event_id(discrepancy, action, now):
    return h16(discrepancy + "|" + action + "|" + now)


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value, confidence=0.9):
    return {
        "kind": "attribute", "entity_type": "decision", "entity_name": name,
        "attribute": "value", "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(confidence),
    }


def entity_fact(entity_type, name, confidence=0.9):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(confidence),
    }


def rel_fact():
    return {
        "kind": "relationship", "entity_type": "decision", "entity_name": "Remove LCD",
        "attribute": None, "value": None, "value_type": None,
        "target_type": "decision", "target_name": "Basic LCD", "relation": "supersedes",
        "evidence": evidence(),
    }


def make_run(content_hash, pass_no, digest, started_at):
    return {
        "run_id": run_id("s", content_hash, "m", "p", pass_no, digest),
        "kind": "extract", "source_id": "s", "content_hash": content_hash,
        "model": "m", "prompt_version": "p", "pass_no": pass_no,
        "output_digest": digest, "started_at": started_at,
    }


def make_obs(run, fact):
    rid = run["run_id"]
    return {
        "observation_id": observation_id(rid, fact), "run_id": rid,
        "claim_key": claim_key(fact), "fact": fact, "message_id": None,
    }


def as_event_dict(e):
    names = ["event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint"]
    return {n: field(e, n) for n in names}


def find_disc(detection, discrepancy):
    found = [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == discrepancy]
    assert len(found) == 1, found
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    r0 = make_run("h0", 1, "d0", "2026-12-01T10:00:00Z")
    r1 = make_run("h1", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = make_run("h1", 2, "d2", "2026-12-09T10:00:01Z")
    runs = [r1, r2, r0]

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

    ct_key = claim_key(attr_fact("Case thickness", "x"))
    wr_key = claim_key(entity_fact("action_item", "Write report"))
    lcd_key = claim_key(rel_fact())
    vc_id = did("value_conflict", ct_key)
    un_id = did("unstable", wr_key)
    sup_id = did("superseded", lcd_key)

    current = {"s": "h1"}

    # --- Step 1 ---
    now1 = "2026-12-09T11:00:00Z"
    ledger = make_ledger(copy.deepcopy(runs), copy.deepcopy(observations), [])
    det1 = discrepancy_detector.detect(ledger, current, now=now1, repo_root=REPO_ROOT)
    ev1 = [as_event_dict(e) for e in field(det1, "new_events")]

    assert [(e["discrepancy_id"], e["action"]) for e in ev1] == [
        (vc_id, "opened"), (un_id, "opened"), (sup_id, "accepted"),
    ]
    for e in ev1:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now1
        assert e["event_id"] == event_id(e["discrepancy_id"], e["action"], now1)
    assert ev1[0]["fingerprint"] == "2 cm|2.5 cm"

    # --- Step 2 ---
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": event_id(vc_id, "resolved", "2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z", "discrepancy_id": vc_id, "action": "resolved",
        "actor": "person:reviewer", "note": None, "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events2 = ev1 + [resolved]
    obs2 = [o for o in observations if o is not o3]
    ledger2 = make_ledger(copy.deepcopy(runs), copy.deepcopy(obs2), copy.deepcopy(events2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=REPO_ROOT)

    assert field(find_disc(det2, vc_id), "status") == "resolved"
    ct_claims = [c for c in field(det2, "claims") if field(c, "claim_key") == ct_key]
    assert len(ct_claims) == 1
    assert field(ct_claims[0], "current_value") == "2.5 cm"

    ev2 = [as_event_dict(e) for e in field(det2, "new_events")]
    assert len(ev2) == 1, ev2
    assert ev2[0]["discrepancy_id"] == un_id
    assert ev2[0]["action"] == "closed"
    assert ev2[0]["note"] == "no longer observed"
    assert ev2[0]["fingerprint"] is None
    assert ev2[0]["at"] == now2
    assert ev2[0]["event_id"] == event_id(un_id, "closed", now2)

    # --- Step 3 ---
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    obs3 = obs2 + [o9]
    events3 = events2 + ev2
    ledger3 = make_ledger(copy.deepcopy(runs), copy.deepcopy(obs3), copy.deepcopy(events3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=REPO_ROOT)

    vc3 = find_disc(det3, vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    ev3 = [as_event_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in ev3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1, ev3
    assert reopened[0]["at"] == now3
    assert reopened[0]["actor"] == "rule:detector"
    assert reopened[0]["event_id"] == event_id(vc_id, "reopened", now3)