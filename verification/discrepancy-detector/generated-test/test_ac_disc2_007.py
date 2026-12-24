# hotdocs-criterion: sha256:65e8ddc2049bc013ec761fa8f4f3869677c20fb37a7febc144dc05b6fcf892c3
import dataclasses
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


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return _LocalLedger
    existing = sys.modules.get("fact_ledger")
    module = None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                module = existing
        except Exception:
            module = None
    if module is None:
        try:
            module = load_module(str(path), "fact_ledger")
        except Exception:
            return _LocalLedger
    return getattr(module, "Ledger", _LocalLedger)


def _evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(),
    }


def _attribute(entity_type, name, attribute, value):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(),
    }


def _relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": _evidence(),
    }


K_DELAY = "entity|risk|delay"
K_COST = "attribute|risk|delay|cost"
K_OWNED = "relationship|action_item|plan|owned_by|person|ada"
K_RAISED = "relationship|action_item|plan|raised_by|person|bo"
K_BO = "entity|person|bo"
K_CY = "entity|person|cy"
K_CYRUS = "entity|person|cyrus"
K_INFORMS = "relationship|action_item|plan|informs|person|cyrus"
K_CASE = "attribute|decision|case|material"


def _obs(obs_id, run_id, claim_key, fact, extra=None):
    if extra:
        fact = dict(fact)
        fact.update(extra)
    o = {"observation_id": obs_id, "run_id": run_id, "claim_key": claim_key,
         "fact": fact, "message_id": None}
    if extra:
        o.update(extra)
    return o


def _build_ledger(with_reopened):
    runs = [
        {"run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1",
         "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": "r2", "kind": "extract", "source_id": "s", "content_hash": "h",
         "model": "m", "prompt_version": "p", "pass_no": 2, "output_digest": "d2",
         "started_at": "2026-12-09T10:00:01Z"},
    ]
    observations = [
        _obs("a1", "r1", K_DELAY, _entity("risk", "Delay")),
        _obs("a2", "r1", K_COST, _attribute("risk", "Delay", "cost", "5k")),
        _obs("a3", "r1", K_OWNED, _relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        _obs("a4", "r2", K_OWNED, _relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        _obs("a5", "r1", K_RAISED, _relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        _obs("a6", "r1", K_BO, _entity("person", "Bo")),
        _obs("a7", "r1", K_CY, _entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),
        _obs("a8", "r1", K_CYRUS, _entity("person", "Cyrus")),
        _obs("a9", "r2", K_CYRUS, _entity("person", "Cyrus")),
        _obs("a10", "r1", K_INFORMS,
             _relationship("action_item", "Plan", "informs", "person", "Cyrus"),
             {"target_key": "entity|person|cy"}),
        _obs("b1", "r1", K_CASE, _attribute("decision", "Case", "material", "plastic")),
        _obs("b2", "r2", K_CASE, _attribute("decision", "Case", "material", "rubber")),
    ]
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", K_CASE)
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
             "fingerprint": "metal|plastic"})
    Ledger = _ledger_class()
    return Ledger(runs=runs, observations=observations, events=events)


def _detect(ledger):
    gen = _gen_dir()
    if gen is not None:
        return discrepancy_detector.detect(
            ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(gen.parent))
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")


def _claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, (key, found)
    return found[0]


def _discs(detection, kind, key=None):
    return [d for d in field(detection, "discrepancies")
            if field(d, "kind") == kind and (key is None or field(d, "claim_key") == key)]


def test_ac_disc2_007_unstable_echoes_and_reopened_resolution():
    detection = _detect(_build_ledger(with_reopened=True))

    unstable = [field(d, "claim_key") for d in _discs(detection, "unstable")]
    assert unstable == [K_DELAY, K_BO, K_CY]
    assert K_COST not in unstable
    assert K_RAISED not in unstable
    assert K_INFORMS not in unstable

    assert field(_claim(detection, K_CASE), "current_value") == "plastic"
    vcs = _discs(detection, "value_conflict", K_CASE)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", K_CASE)
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert [e for e in field(detection, "new_events")
            if field(e, "discrepancy_id") == vc_id] == []


def test_ac_disc2_007_without_reopened_resolution_stands():
    detection = _detect(_build_ledger(with_reopened=False))

    vcs = _discs(detection, "value_conflict", K_CASE)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(_claim(detection, K_CASE), "current_value") == "rubber"