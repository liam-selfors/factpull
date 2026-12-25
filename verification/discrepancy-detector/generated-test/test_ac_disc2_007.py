# hotdocs-criterion: sha256:ecd46b51d948047a1e58e50d614c8ede6d75e4d32d709811125aeec5cca7629c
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and hasattr(existing, "Ledger"):
            return existing.Ledger
        here = Path(discrepancy_detector.__file__).resolve()
        gen = None
        for p in here.parents:
            if p.name == "gen":
                gen = p
                break
        candidates = []
        local = Path.cwd() / "gen" / "fact-ledger"
        candidates.append(local)
        if gen is not None:
            candidates.append(gen / "fact-ledger")
        for base in candidates:
            flat = base / "fact_ledger.py"
            pkg = base / "fact_ledger" / "__init__.py"
            path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
            if path is not None:
                mod = load_module(str(path), "fact_ledger")
                return mod.Ledger
    except Exception:
        pass
    return _LocalLedger


def _sha16(text):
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
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version,
                            str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False))


SOURCE = "s"
HASH = "h"
MODEL = "m"
PROMPT = "p"
NOW = "2026-12-09T11:00:00Z"


def evidence():
    return {"source_id": SOURCE, "location": None, "quote": "q", "confidence": 0.9}


def entity(entity_type, name):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def attribute(entity_type, name, attr, value):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attr, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": evidence(),
    }


def relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": evidence(),
    }


def make_run(pass_no, started_at):
    digest = "d" + str(pass_no)
    return {
        "run_id": run_id(SOURCE, HASH, MODEL, PROMPT, pass_no, digest),
        "kind": "extract", "source_id": SOURCE, "content_hash": HASH,
        "model": MODEL, "prompt_version": PROMPT, "pass_no": pass_no,
        "output_digest": digest, "started_at": started_at,
    }


R1 = make_run(1, "2026-12-09T10:00:00Z")
R2 = make_run(2, "2026-12-09T10:00:01Z")


def make_obs(run, fact, extra=None):
    obs = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if extra:
        obs.update(extra)
    return obs


def build_observations():
    a7_fact = entity("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = relationship("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"
    return [
        make_obs(R1, entity("risk", "Delay")),
        make_obs(R1, attribute("risk", "Delay", "cost", "5k")),
        make_obs(R1, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        make_obs(R2, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        make_obs(R1, relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        make_obs(R1, entity("person", "Bo")),
        make_obs(R1, a7_fact, {"entity_key": "entity|person|cyrus"}),
        make_obs(R1, entity("person", "Cyrus")),
        make_obs(R2, entity("person", "Cyrus")),
        make_obs(R1, a10_fact, {"target_key": "entity|person|cy"}),
        make_obs(R1, attribute("decision", "Case", "material", "plastic")),
        make_obs(R2, attribute("decision", "Case", "material", "rubber")),
    ]


CASE_KEY = "attribute|decision|case|material"


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)


def build_events(with_reopened):
    did = vc_id()
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": did,
         "action": "opened", "actor": "rule:detector", "note": None, "value": None,
         "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": did,
         "action": "resolved", "actor": "person:reviewer", "note": None,
         "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if with_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": did,
             "action": "reopened", "actor": "rule:detector", "note": None,
             "value": None, "fingerprint": "metal|plastic"}
        )
    return events


def run_detect(with_reopened):
    ledger_cls = _ledger_class()
    ledger = ledger_cls(
        runs=[dict(R1), dict(R2)],
        observations=build_observations(),
        events=build_events(with_reopened),
    )
    return discrepancy_detector.detect(ledger, {SOURCE: HASH}, now=NOW)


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


def test_unstable_echo_suppression_and_reopened_resolution():
    detection = run_detect(with_reopened=True)
    discs = field(detection, "discrepancies")

    unstable = [d for d in discs if field(d, "kind") == "unstable"]
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]

    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert "attribute|risk|delay|cost" not in unstable_keys
    assert "relationship|action_item|plan|raised_by|person|bo" not in unstable_keys
    assert "relationship|action_item|plan|informs|person|cyrus" not in unstable_keys

    assert field(case_claim(detection), "current_value") == "plastic"
    vc = value_conflict(detection)
    assert field(vc, "discrepancy_id") == vc_id()
    assert field(vc, "status") == "open"

    case_ids = {discrepancy_detector.discrepancy_id(k, CASE_KEY)
                for k in discrepancy_detector.VALUE_KINDS}
    for ev in field(detection, "new_events"):
        assert field(ev, "discrepancy_id") not in case_ids


def test_resolution_counts_without_reopened_event():
    detection = run_detect(with_reopened=False)
    vc = value_conflict(detection)
    assert field(vc, "status") == "resolved"
    assert field(case_claim(detection), "current_value") == "rubber"