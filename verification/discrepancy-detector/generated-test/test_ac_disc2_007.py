# hotdocs-criterion: sha256:871a0168c43b9e86a577d65afa8b29c0b31c02542edde6ee529d97e44794c7ed
import dataclasses
import hashlib
import importlib.util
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    except StopIteration:
        return _FallbackLedger
    base = gen / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        path = base / "fact_ledger.py"
    elif (base / "fact_ledger" / "__init__.py").is_file():
        path = base / "fact_ledger" / "__init__.py"
    else:
        return _FallbackLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None) and Path(existing.__file__).resolve() == path.resolve():
        module = existing
    else:
        module = load_module(str(path), "fact_ledger")
    return getattr(module, "Ledger", _FallbackLedger)


def make_ledger(runs, observations, events):
    cls = _ledger_class()
    try:
        return cls(runs=runs, observations=observations, events=events)
    except TypeError:
        return _FallbackLedger(runs=runs, observations=observations, events=events)


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def disc_id(kind, claim_key):
    return sha16(kind + "|" + claim_key)


def evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity_fact(entity_type, entity_name):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": entity_name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def attribute_fact(entity_type, entity_name, attribute, value):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": entity_name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def relationship_fact(entity_type, entity_name, relation, target_type, target_name):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": entity_name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": evidence(),
    }


def norm(text):
    return " ".join(str(text).casefold().split())


def ckey(fact):
    k = fact["kind"]
    if k == "entity":
        return "|".join(["entity", fact["entity_type"], norm(fact["entity_name"])])
    if k == "attribute":
        return "|".join(["attribute", fact["entity_type"], norm(fact["entity_name"]), norm(fact["attribute"])])
    return "|".join(["relationship", fact["entity_type"], norm(fact["entity_name"]), norm(fact["relation"]),
                     fact["target_type"], norm(fact["target_name"])])


def obs(oid, run_id, fact, extra=None):
    record = {"observation_id": oid, "run_id": run_id, "claim_key": ckey(fact), "fact": fact, "message_id": None}
    if extra:
        for k, v in extra.items():
            record[k] = v
            fact[k] = v
    return record


CASE_KEY = "attribute|decision|case|material"
VC_ID = disc_id("value_conflict", CASE_KEY)


def build(with_reopened):
    runs = [
        {"run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": "r2", "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 2, "output_digest": "d2", "started_at": "2026-12-09T10:00:01Z"},
    ]
    observations = [
        obs("a1", "r1", entity_fact("risk", "Delay")),
        obs("a2", "r1", attribute_fact("risk", "Delay", "cost", "5k")),
        obs("a3", "r1", relationship_fact("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a4", "r2", relationship_fact("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a5", "r1", relationship_fact("action_item", "Plan", "raised_by", "person", "Bo")),
        obs("a6", "r1", entity_fact("person", "Bo")),
        obs("a7", "r1", entity_fact("person", "Cy"), {"entity_key": "entity|person|cyrus"}),
        obs("a8", "r1", entity_fact("person", "Cyrus")),
        obs("a9", "r2", entity_fact("person", "Cyrus")),
        obs("a10", "r1", relationship_fact("action_item", "Plan", "informs", "person", "Cyrus"),
            {"target_key": "entity|person|cy"}),
        obs("b1", "r1", attribute_fact("decision", "Case", "material", "plastic")),
        obs("b2", "r2", attribute_fact("decision", "Case", "material", "rubber")),
    ]
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": VC_ID, "action": "opened",
         "actor": "rule:detector", "note": None, "value": None, "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": VC_ID, "action": "resolved",
         "actor": "person:reviewer", "note": None, "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if with_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": VC_ID, "action": "reopened",
             "actor": "rule:detector", "note": None, "value": None, "fingerprint": "metal|plastic"})
    return make_ledger(runs, observations, events)


def case_claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == CASE_KEY]
    assert len(matches) == 1
    return matches[0]


def value_conflict(detection):
    matches = [d for d in field(detection, "discrepancies")
               if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY]
    assert len(matches) == 1
    assert field(matches[0], "discrepancy_id") == VC_ID
    return matches[0]


def test_ac_disc2_007_unstable_echoes_and_reopened_resolution():
    ledger = build(with_reopened=True)
    detection = discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")

    unstable = [field(d, "claim_key") for d in field(detection, "discrepancies") if field(d, "kind") == "unstable"]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    for echo in ("attribute|risk|delay|cost",
                 "relationship|action_item|plan|raised_by|person|bo",
                 "relationship|action_item|plan|informs|person|cyrus"):
        assert echo not in unstable

    assert field(case_claim(detection), "current_value") == "plastic"
    assert field(value_conflict(detection), "status") == "open"
    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == VC_ID] == []


def test_ac_disc2_007_without_reopened_resolution_holds():
    ledger = build(with_reopened=False)
    detection = discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")

    assert field(value_conflict(detection), "status") == "resolved"
    assert field(case_claim(detection), "current_value") == "rubber"