# hotdocs-criterion: sha256:e9a82b378d37721f2cf6635571229b0846a3b426e1944da73d8deeaed27d44d0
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


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


def _repo_root():
    cwd_gen = Path(os.getcwd()) / "gen" / "fact-ledger"
    if cwd_gen.is_dir():
        return os.getcwd()
    gen = _gen_dir()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return str(gen.parent)
    return os.getcwd()


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    candidates = []
    root = _repo_root()
    candidates.append(Path(root) / "gen" / "fact-ledger")
    gen = _gen_dir()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get("fact_ledger")
        try:
            if existing is not None and getattr(existing, "__file__", None) and \
                    os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                mod = existing
            else:
                mod = load_module(str(path), "fact_ledger")
            return mod.Ledger
        except Exception:
            continue
    return _LocalLedger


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


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def did(kind, key):
    return sha16(kind + "|" + key)


def eid(discrepancy_id, action, at):
    return sha16(discrepancy_id + "|" + action + "|" + at)


def evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity(etype, name):
    return {
        "kind": "entity", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def attribute(etype, name, attr, value):
    return {
        "kind": "attribute", "entity_type": etype, "entity_name": name,
        "attribute": attr, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def relationship(etype, name, relation, ttype, tname):
    return {
        "kind": "relationship", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": ttype, "target_name": tname, "relation": relation,
        "evidence": evidence(),
    }


CASE_KEY = "attribute|decision|case|material"
VC_ID = did("value_conflict", CASE_KEY)


def build_ledger(with_reopen):
    r1_id = run_id("s", "h", "m", "p", 1, "d1")
    r2_id = run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {"run_id": r1_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": r2_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 2, "output_digest": "d2", "started_at": "2026-12-09T10:00:01Z"},
    ]
    observations = []

    def obs(rid, fact, extra=None):
        f = dict(fact)
        if extra:
            f.update(extra)
        o = {
            "observation_id": observation_id(rid, f),
            "run_id": rid,
            "claim_key": claim_key(f),
            "fact": f,
            "message_id": None,
        }
        if extra:
            o.update(extra)
        observations.append(o)
        return o

    obs(r1_id, entity("risk", "Delay"))  # a1
    obs(r1_id, attribute("risk", "Delay", "cost", "5k"))  # a2
    obs(r1_id, relationship("action_item", "Plan", "owned_by", "person", "Ada"))  # a3
    obs(r2_id, relationship("action_item", "Plan", "owned_by", "person", "Ada"))  # a4
    obs(r1_id, relationship("action_item", "Plan", "raised_by", "person", "Bo"))  # a5
    obs(r1_id, entity("person", "Bo"))  # a6
    obs(r1_id, entity("person", "Cy"), {"entity_key": "entity|person|cyrus"})  # a7
    obs(r1_id, entity("person", "Cyrus"))  # a8
    obs(r2_id, entity("person", "Cyrus"))  # a9
    obs(r1_id, relationship("action_item", "Plan", "informs", "person", "Cyrus"),
        {"target_key": "entity|person|cy"})  # a10
    obs(r1_id, attribute("decision", "Case", "material", "plastic"))  # b1
    obs(r2_id, attribute("decision", "Case", "material", "rubber"))  # b2

    events = [
        {"event_id": eid(VC_ID, "opened", "2026-12-09T09:00:00Z"), "at": "2026-12-09T09:00:00Z",
         "discrepancy_id": VC_ID, "action": "opened", "actor": "rule:detector", "note": None,
         "value": None, "fingerprint": "plastic|rubber"},
        {"event_id": eid(VC_ID, "resolved", "2026-12-09T09:30:00Z"), "at": "2026-12-09T09:30:00Z",
         "discrepancy_id": VC_ID, "action": "resolved", "actor": "person:reviewer", "note": None,
         "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if with_reopen:
        events.append(
            {"event_id": eid(VC_ID, "reopened", "2026-12-09T09:45:00Z"), "at": "2026-12-09T09:45:00Z",
             "discrepancy_id": VC_ID, "action": "reopened", "actor": "rule:detector", "note": None,
             "value": None, "fingerprint": "metal|plastic"})
    ledger_cls = _ledger_class()
    return ledger_cls(runs=runs, observations=observations, events=events)


def run_detect(with_reopen):
    ledger = build_ledger(with_reopen)
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z",
                                       repo_root=_repo_root())


def case_claim(detection):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == CASE_KEY]
    assert len(found) == 1
    return found[0]


def case_conflicts(detection):
    return [d for d in field(detection, "discrepancies")
            if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY]


def test_unstable_suppression_and_reopened_resolution():
    detection = run_detect(True)
    discrepancies = field(detection, "discrepancies")
    unstable = [field(d, "claim_key") for d in discrepancies if field(d, "kind") == "unstable"]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    a2_key = claim_key(attribute("risk", "Delay", "cost", "5k"))
    a5_key = claim_key(relationship("action_item", "Plan", "raised_by", "person", "Bo"))
    a10_key = claim_key(relationship("action_item", "Plan", "informs", "person", "Cyrus"))
    for key in (a2_key, a5_key, a10_key):
        assert key not in unstable

    assert field(case_claim(detection), "current_value") == "plastic"
    conflicts = case_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "open"
    assert field(conflicts[0], "discrepancy_id") == VC_ID
    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == VC_ID] == []


def test_resolution_holds_without_reopened_event():
    detection = run_detect(False)
    conflicts = case_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "resolved"
    assert field(case_claim(detection), "current_value") == "rubber"