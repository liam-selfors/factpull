# hotdocs-criterion: sha256:dfdc98b8d8855b9e0814da8e68a24e8b5b0902e287588d15195bf81d5a92fa16
import dataclasses
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


@dataclasses.dataclass(eq=True)
class _StandInLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _StandInLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return _StandInLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _StandInLedger


def _repo_root():
    gen = _gen_dir()
    return str(gen.parent) if gen is not None else "."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def did(kind, claim_key):
    return sha16(kind + "|" + claim_key)


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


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


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value):
    return {
        "kind": "attribute", "entity_type": "decision", "entity_name": name,
        "attribute": "value", "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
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


def make_run(content_hash, pass_no, started_at, digest):
    rid = run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid, "kind": "extract", "source_id": "s", "content_hash": content_hash,
        "model": "m", "prompt_version": "p", "pass_no": pass_no,
        "output_digest": digest, "started_at": started_at,
    }


def make_obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def event_dict(ev):
    return {k: field(ev, k) for k in
            ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")}


def test_ac_disc2_003_status_and_audit_events():
    Ledger = _ledger_class()
    repo_root = _repo_root()

    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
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

    ck_attr = "attribute|decision|case thickness|value"
    ck_action = "entity|action_item|write report"
    ck_rel = "relationship|decision|remove lcd|supersedes|decision|basic lcd"
    assert o1["claim_key"] == ck_attr
    assert o3["claim_key"] == ck_action
    assert o5["claim_key"] == ck_rel

    vc_id = did("value_conflict", ck_attr)
    un_id = did("unstable", ck_action)
    su_id = did("superseded", ck_rel)
    current = {"s": "h1"}

    # Phase 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = Ledger(runs=list(runs), observations=list(observations), events=[])
    det = discrepancy_detector.detect(ledger, current, now=now1, repo_root=repo_root)
    events1 = [event_dict(e) for e in field(det, "new_events")]
    assert [(e["action"], e["discrepancy_id"]) for e in events1] == [
        ("opened", vc_id), ("opened", un_id), ("accepted", su_id)]
    for e in events1:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now1
        assert e["event_id"] == sha16(e["discrepancy_id"] + "|" + e["action"] + "|" + now1)
    assert events1[0]["fingerprint"] == "2 cm|2.5 cm"

    # Phase 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z", "discrepancy_id": vc_id, "action": "resolved",
        "actor": "person:reviewer", "note": None, "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events = events1 + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = Ledger(runs=list(runs), observations=list(observations2), events=list(events))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    vc2 = [d for d in field(det2, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc2) == 1
    assert field(vc2[0], "status") == "resolved"
    attr_claims = [c for c in field(det2, "claims") if field(c, "claim_key") == ck_attr]
    assert len(attr_claims) == 1
    assert field(attr_claims[0], "current_value") == "2.5 cm"

    events2 = [event_dict(e) for e in field(det2, "new_events")]
    assert len(events2) == 1
    assert events2[0]["action"] == "closed"
    assert events2[0]["discrepancy_id"] == un_id
    assert events2[0]["note"] == "no longer observed"
    assert events2[0]["fingerprint"] is None

    # Phase 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    ledger3 = Ledger(runs=list(runs), observations=list(observations3),
                     events=list(events + events2))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = [d for d in field(det3, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc3) == 1
    assert field(vc3[0], "status") == "open"
    assert list(field(vc3[0], "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3[0], "opened_at") == now3

    events3 = [event_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in events3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1
    assert reopened[0]["at"] == now3
    assert reopened[0]["event_id"] == sha16(vc_id + "|reopened|" + now3)