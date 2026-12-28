# hotdocs-criterion: sha256:bb27ff261873ca16f28107a0e662b5484ccb69effacfd4652f7f38ed7588a079
import dataclasses
import hashlib
import importlib.util
import json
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


def _find_gen():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        return None
    return None


def _fact_ledger_path():
    gen = _find_gen()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        return base / "fact_ledger.py"
    if (base / "fact_ledger" / "__init__.py").is_file():
        return base / "fact_ledger" / "__init__.py"
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    path = _fact_ledger_path()
    if path is None:
        return _LocalLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _detect_kwargs():
    gen = _find_gen()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return {"repo_root": str(gen.parent)}
    return {}


def sha16(text):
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
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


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


def make_run(content_hash, pass_no, started_at):
    digest = "d" + str(pass_no) + content_hash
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


def event_dict(ev):
    return {
        name: field(ev, name)
        for name in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def find_disc(detection, kind):
    found = [d for d in field(detection, "discrepancies") if field(d, "kind") == kind]
    assert len(found) == 1, (kind, field(detection, "discrepancies"))
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    Ledger = _ledger_class()
    kwargs = _detect_kwargs()

    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z")
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z")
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

    current = {"s": "h1"}
    attr_key = claim_key(attr_fact("Case thickness", "x"))
    unstable_key = claim_key(entity_fact("action_item", "Write report"))
    rel_key = claim_key(rel_fact())

    vc_id = sha16("value_conflict|" + attr_key)
    un_id = sha16("unstable|" + unstable_key)
    sup_id = sha16("superseded|" + rel_key)
    assert discrepancy_detector.discrepancy_id("value_conflict", attr_key) == vc_id

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger, current, now=now1, **kwargs)
    events1 = [event_dict(e) for e in field(det1, "new_events")]
    assert [(e["action"], e["discrepancy_id"]) for e in events1] == [
        ("opened", vc_id),
        ("opened", un_id),
        ("accepted", sup_id),
    ]
    for e in events1:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now1
        assert e["event_id"] == sha16(e["discrepancy_id"] + "|" + e["action"] + "|" + now1)
    assert events1[0]["fingerprint"] == "2 cm|2.5 cm"
    assert field(find_disc(det1, "value_conflict"), "discrepancy_id") == vc_id
    assert field(find_disc(det1, "unstable"), "discrepancy_id") == un_id
    assert field(find_disc(det1, "superseded"), "discrepancy_id") == sup_id

    # Step 2
    resolved_at = "2026-12-09T12:00:00Z"
    resolved = {
        "event_id": sha16(vc_id + "|resolved|" + resolved_at),
        "at": resolved_at,
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events = events1 + [resolved]
    observations2 = [o for o in observations if o["observation_id"] != o3["observation_id"]]
    now2 = "2026-12-09T13:00:00Z"
    ledger2 = Ledger(runs=list(runs), observations=list(observations2), events=list(events))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, **kwargs)

    vc2 = find_disc(det2, "value_conflict")
    assert field(vc2, "discrepancy_id") == vc_id
    assert field(vc2, "status") == "resolved"
    claims2 = [c for c in field(det2, "claims") if field(c, "claim_key") == attr_key]
    assert len(claims2) == 1
    assert field(claims2[0], "current_value") == "2.5 cm"

    events2 = [event_dict(e) for e in field(det2, "new_events")]
    assert len(events2) == 1
    closed = events2[0]
    assert closed["action"] == "closed"
    assert closed["discrepancy_id"] == un_id
    assert closed["note"] == "no longer observed"
    assert closed["fingerprint"] is None
    assert closed["at"] == now2
    assert closed["actor"] == "rule:detector"
    assert closed["event_id"] == sha16(un_id + "|closed|" + now2)

    # Step 3
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3_in = events + events2
    now3 = "2026-12-09T14:00:00Z"
    ledger3 = Ledger(runs=list(runs), observations=list(observations3), events=list(events3_in))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, **kwargs)

    vc3 = find_disc(det3, "value_conflict")
    assert field(vc3, "discrepancy_id") == vc_id
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    events3 = [event_dict(e) for e in field(det3, "new_events")]
    reopened = [e for e in events3 if e["discrepancy_id"] == vc_id and e["action"] == "reopened"]
    assert len(reopened) == 1
    assert reopened[0]["at"] == now3
    assert reopened[0]["actor"] == "rule:detector"
    assert reopened[0]["event_id"] == sha16(vc_id + "|reopened|" + now3)