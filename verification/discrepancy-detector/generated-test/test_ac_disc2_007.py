# hotdocs-criterion: sha256:f1d6b75ec2605147aad55e34301e8e949477a9f9220966e560a13c8195cc96b2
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


CASE_KEY = "attribute|decision|case|material"


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        return "|".join(["entity", fact["entity_type"], _norm(fact["entity_name"])])
    if kind == "attribute":
        return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])
    return "|".join([
        "relationship", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["relation"]),
        fact["target_type"], _norm(fact["target_name"]),
    ])


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _discrepancy_id(kind, claim_key):
    return _h16(kind + "|" + claim_key)


def _evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name, "attribute": None,
        "value": None, "value_type": None, "target_type": None, "target_name": None,
        "relation": None, "evidence": _evidence(),
    }


def _attribute(entity_type, name, attribute, value):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name, "attribute": attribute,
        "value": value, "value_type": "string", "target_type": None, "target_name": None,
        "relation": None, "evidence": _evidence(),
    }


def _relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name, "attribute": None,
        "value": None, "value_type": None, "target_type": target_type, "target_name": target_name,
        "relation": relation, "evidence": _evidence(),
    }


def _build(with_reopened):
    r1_id = _run_id("s", "h", "m", "p", 1, "d1")
    r2_id = _run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {"run_id": r1_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": r2_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 2, "output_digest": "d2", "started_at": "2026-12-09T10:00:01Z"},
    ]

    a7_fact = _entity("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = _relationship("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"

    specs = [
        ("a1", r1_id, _entity("risk", "Delay"), {}),
        ("a2", r1_id, _attribute("risk", "Delay", "cost", "5k"), {}),
        ("a3", r1_id, _relationship("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        ("a4", r2_id, _relationship("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        ("a5", r1_id, _relationship("action_item", "Plan", "raised_by", "person", "Bo"), {}),
        ("a6", r1_id, _entity("person", "Bo"), {}),
        ("a7", r1_id, a7_fact, {"entity_key": "entity|person|cyrus"}),
        ("a8", r1_id, _entity("person", "Cyrus"), {}),
        ("a9", r2_id, _entity("person", "Cyrus"), {}),
        ("a10", r1_id, a10_fact, {"target_key": "entity|person|cy"}),
        ("b1", r1_id, _attribute("decision", "Case", "material", "plastic"), {}),
        ("b2", r2_id, _attribute("decision", "Case", "material", "rubber"), {}),
    ]
    observations = []
    keys = {}
    for name, rid, fact, extra in specs:
        obs = {
            "observation_id": _observation_id(rid, fact),
            "run_id": rid,
            "claim_key": _claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs.update(extra)
        observations.append(obs)
        keys[name] = obs["claim_key"]

    did = _discrepancy_id("value_conflict", CASE_KEY)
    events = [
        {"event_id": "ev-open", "at": "2026-12-09T09:00:00Z", "discrepancy_id": did, "action": "opened",
         "actor": "rule:detector", "note": None, "value": None, "fingerprint": "plastic|rubber"},
        {"event_id": "ev-resolve", "at": "2026-12-09T09:30:00Z", "discrepancy_id": did, "action": "resolved",
         "actor": "person:reviewer", "note": None, "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if with_reopened:
        events.append(
            {"event_id": "ev-reopen", "at": "2026-12-09T09:45:00Z", "discrepancy_id": did, "action": "reopened",
             "actor": "rule:detector", "note": None, "value": None, "fingerprint": "metal|plastic"}
        )
    return Ledger(runs=runs, observations=observations, events=events), keys, did


def _detect(ledger, repo_root):
    return discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )


def _case_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == CASE_KEY]
    assert len(claims) == 1
    return claims[0]


def _case_conflict(detection):
    found = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(found) == 1
    return found[0]


def test_ac_disc2_007_unstable_echoes_and_reopened_resolution(tmp_path):
    ledger, keys, did = _build(with_reopened=True)
    assert keys["b1"] == CASE_KEY
    assert keys["a7"] == "entity|person|cy"
    assert discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY) == did
    detection = _detect(ledger, tmp_path)

    unstable = [d for d in field(detection, "discrepancies") if field(d, "kind") == "unstable"]
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]
    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert keys["a2"] not in unstable_keys
    assert keys["a5"] not in unstable_keys
    assert keys["a10"] not in unstable_keys

    assert field(_case_claim(detection), "current_value") == "plastic"
    conflict = _case_conflict(detection)
    assert field(conflict, "discrepancy_id") == did
    assert field(conflict, "status") == "open"
    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == did] == []


def test_ac_disc2_007_without_reopened_event_stays_resolved(tmp_path):
    ledger, keys, did = _build(with_reopened=False)
    detection = _detect(ledger, tmp_path)

    conflict = _case_conflict(detection)
    assert field(conflict, "discrepancy_id") == did
    assert field(conflict, "status") == "resolved"
    assert field(_case_claim(detection), "current_value") == "rubber"