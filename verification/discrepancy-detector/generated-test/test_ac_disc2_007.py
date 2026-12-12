# hotdocs-criterion: sha256:e155a67319b1a302a18440482848a65ec3571ca4b1f40c00300c4f8b61d89a1b
import dataclasses
import hashlib
import importlib.util
import json
import os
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


# ---- fact-ledger key functions, as its interface documents them ----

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
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    raw = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    raw = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    candidates = []
    candidates.append(Path(os.getcwd()) / "gen" / "fact-ledger")
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in candidates:
        if not base.is_dir():
            continue
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    try:
        path = _find_fact_ledger_path()
        if path is None:
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve() and hasattr(existing, "Ledger"):
                return existing.Ledger
        module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


# ---- fixture ----

EVIDENCE = {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, entity_name, attribute=None, value=None, value_type=None,
          target_type=None, target_name=None, relation=None):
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
        "evidence": dict(EVIDENCE),
    }


def entity(t, n):
    return _fact("entity", t, n)


def attribute(t, n, a, v):
    return _fact("attribute", t, n, attribute=a, value=v, value_type="string")


def relationship(t, n, rel, tt, tn):
    return _fact("relationship", t, n, target_type=tt, target_name=tn, relation=rel)


def _run(pass_no, started_at):
    digest = "d" + str(pass_no)
    rid = run_id("s", "h", "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(run, fact, extra=None):
    fact = dict(fact)
    if extra:
        fact.update(extra)
    o = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if extra:
        o.update(extra)
    return o


VC_KEY = "attribute|decision|case|material"


def _build(with_reopened):
    r1 = _run(1, "2026-12-09T10:00:00Z")
    r2 = _run(2, "2026-12-09T10:00:01Z")
    observations = [
        _obs(r1, entity("risk", "Delay")),
        _obs(r1, attribute("risk", "Delay", "cost", "5k")),
        _obs(r1, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        _obs(r2, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        _obs(r1, relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        _obs(r1, entity("person", "Bo")),
        _obs(r1, entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),
        _obs(r1, entity("person", "Cyrus")),
        _obs(r2, entity("person", "Cyrus")),
        _obs(r1, relationship("action_item", "Plan", "informs", "person", "Cyrus"),
             {"target_key": "entity|person|cy"}),
        _obs(r1, attribute("decision", "Case", "material", "plastic")),
        _obs(r2, attribute("decision", "Case", "material", "rubber")),
    ]
    did = discrepancy_detector.discrepancy_id("value_conflict", VC_KEY)
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": did,
         "action": "opened", "actor": "rule:detector", "note": None, "value": None,
         "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": did,
         "action": "resolved", "actor": "person:liam", "note": None, "value": "rubber",
         "fingerprint": "plastic|rubber"},
    ]
    if with_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": did,
             "action": "reopened", "actor": "rule:detector", "note": None, "value": None,
             "fingerprint": "metal|plastic"})
    Ledger = _ledger_class()
    return Ledger(runs=[r1, r2], observations=observations, events=events), did


def _detect(ledger):
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")


def _claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert found, "no claim " + key
    return found[0]


def _vc(detection):
    found = [d for d in field(detection, "discrepancies")
             if field(d, "kind") == "value_conflict" and field(d, "claim_key") == VC_KEY]
    assert len(found) == 1
    return found[0]


def test_unstable_echo_suppression_and_reopened_resolution():
    ledger, did = _build(True)
    detection = _detect(ledger)

    unstable = [field(d, "claim_key") for d in field(detection, "discrepancies")
                if field(d, "kind") == "unstable"]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    a2_key = "attribute|risk|delay|cost"
    a5_key = "relationship|action_item|plan|raised_by|person|bo"
    a10_key = "relationship|action_item|plan|informs|person|cyrus"
    for key in (a2_key, a5_key, a10_key):
        assert key not in unstable

    assert field(_claim(detection, VC_KEY), "current_value") == "plastic"
    vc = _vc(detection)
    assert field(vc, "status") == "open"
    assert field(vc, "discrepancy_id") == did
    assert [e for e in field(detection, "new_events")
            if field(e, "discrepancy_id") == did] == []


def test_resolution_counts_without_reopened_event():
    ledger, did = _build(False)
    detection = _detect(ledger)
    vc = _vc(detection)
    assert field(vc, "status") == "resolved"
    assert field(_claim(detection, VC_KEY), "current_value") == "rubber"