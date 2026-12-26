# hotdocs-criterion: sha256:4be565e2c23feff7567fd45c1ca9402b2cfad4a0156f13d713295de05eb61f37
import dataclasses
import importlib.util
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


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _find_gen():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    candidate = Path.cwd() / "gen"
    if candidate.is_dir():
        return candidate
    return None


def _ledger_class():
    candidates = []
    existing = sys.modules.get("fact_ledger")
    if existing is not None and hasattr(existing, "Ledger"):
        return existing.Ledger
    for gen in (Path.cwd() / "gen", _find_gen()):
        if gen is None:
            continue
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                candidates.append(path)
    for path in candidates:
        try:
            module = load_module(str(path), "fact_ledger")
            return module.Ledger
        except Exception:
            continue
    return _FallbackLedger


EVIDENCE = {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity(entity_type, name):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": dict(EVIDENCE),
    }


def attribute(entity_type, name, attr, value):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attr, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": dict(EVIDENCE),
    }


def relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": dict(EVIDENCE),
    }


def obs(oid, run_id, fact, extra=None):
    record = {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if extra:
        record.update(extra)
    return record


def run(rid, pass_no, started_at):
    return {
        "run_id": rid, "kind": "extract", "source_id": "s", "content_hash": "h",
        "model": "m", "prompt_version": "p", "pass_no": pass_no,
        "output_digest": "d" + rid, "started_at": started_at,
    }


CASE_KEY = "attribute|decision|case|material"


def build_ledger(with_reopened):
    runs = [
        run("r1", 1, "2026-12-09T10:00:00Z"),
        run("r2", 2, "2026-12-09T10:00:01Z"),
    ]
    observations = [
        obs("a1", "r1", entity("risk", "Delay")),
        obs("a2", "r1", attribute("risk", "Delay", "cost", "5k")),
        obs("a3", "r1", relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a4", "r2", relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a5", "r1", relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        obs("a6", "r1", entity("person", "Bo")),
        obs("a7", "r1", entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),
        obs("a8", "r1", entity("person", "Cyrus")),
        obs("a9", "r2", entity("person", "Cyrus")),
        obs("a10", "r1", relationship("action_item", "Plan", "informs", "person", "Cyrus"),
            {"target_key": "entity|person|cy"}),
        obs("b1", "r1", attribute("decision", "Case", "material", "plastic")),
        obs("b2", "r2", attribute("decision", "Case", "material", "rubber")),
    ]
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": vc_id,
         "action": "opened", "actor": "rule:detector", "note": None, "value": None,
         "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": vc_id,
         "action": "resolved", "actor": "person:reviewer", "note": None, "value": "rubber",
         "fingerprint": "plastic|rubber"},
    ]
    if with_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": vc_id,
             "action": "reopened", "actor": "rule:detector", "note": None, "value": None,
             "fingerprint": "metal|plastic"}
        )
    ledger_cls = _ledger_class()
    return ledger_cls(runs=runs, observations=observations, events=events)


def run_detect(with_reopened):
    ledger = build_ledger(with_reopened)
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")


def case_claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == CASE_KEY]
    assert len(matches) == 1
    return matches[0]


def value_conflict(detection):
    matches = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(matches) == 1
    return matches[0]


def test_ac_disc2_007_unstable_echoes_and_reopened_resolution():
    detection = run_detect(with_reopened=True)
    discrepancies = field(detection, "discrepancies")

    unstable = [field(d, "claim_key") for d in discrepancies if field(d, "kind") == "unstable"]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    a2_key = _claim_key(attribute("risk", "Delay", "cost", "5k"))
    a5_key = _claim_key(relationship("action_item", "Plan", "raised_by", "person", "Bo"))
    a10_key = _claim_key(relationship("action_item", "Plan", "informs", "person", "Cyrus"))
    for key in (a2_key, a5_key, a10_key):
        assert key not in unstable

    assert field(case_claim(detection), "current_value") == "plastic"
    vc = value_conflict(detection)
    assert field(vc, "status") == "open"

    case_ids = {discrepancy_detector.discrepancy_id(k, CASE_KEY) for k in discrepancy_detector.VALUE_KINDS}
    for event in field(detection, "new_events"):
        assert field(event, "discrepancy_id") not in case_ids


def test_ac_disc2_007_without_reopened_event_stays_resolved():
    detection = run_detect(with_reopened=False)
    vc = value_conflict(detection)
    assert field(vc, "status") == "resolved"
    assert field(case_claim(detection), "current_value") == "rubber"