# hotdocs-criterion: sha256:7e729222e0ef505ceb23759f8a7d6dcb158d87e90a70b09e50c808d17a79c32f
import dataclasses
import hashlib
import importlib.util
import json
import os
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


NOW = "2026-12-09T11:00:00Z"


def _gen_dir():
    for p in Path(discrepancy_detector.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _repo_root():
    gen = _gen_dir()
    if gen is not None:
        return str(gen.parent)
    return "."


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        gen = _gen_dir()
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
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
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def base_fact(kind, entity_type, entity_name):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def entity(entity_type, name):
    return base_fact("entity", entity_type, name)


def attribute(entity_type, name, attr, value):
    f = base_fact("attribute", entity_type, name)
    f["attribute"] = attr
    f["value"] = value
    f["value_type"] = "string"
    return f


def relationship(entity_type, name, relation, target_type, target_name):
    f = base_fact("relationship", entity_type, name)
    f["relation"] = relation
    f["target_type"] = target_type
    f["target_name"] = target_name
    return f


def make_run(pass_no, started_at):
    digest = "digest" + str(pass_no)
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


CASE_KEY = "attribute|decision|case|material"


def build_ledger(with_reopened):
    r1 = make_run(1, "2026-12-09T10:00:00Z")
    r2 = make_run(2, "2026-12-09T10:00:01Z")

    a7_fact = entity("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = relationship("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"

    observations = [
        make_obs(r1, entity("risk", "Delay")),  # a1
        make_obs(r1, attribute("risk", "Delay", "cost", "5k")),  # a2
        make_obs(r1, relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a3
        make_obs(r2, relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a4
        make_obs(r1, relationship("action_item", "Plan", "raised_by", "person", "Bo")),  # a5
        make_obs(r1, entity("person", "Bo")),  # a6
        make_obs(r1, a7_fact, {"entity_key": "entity|person|cyrus"}),  # a7
        make_obs(r1, entity("person", "Cyrus")),  # a8
        make_obs(r2, entity("person", "Cyrus")),  # a9
        make_obs(r1, a10_fact, {"target_key": "entity|person|cy"}),  # a10
        make_obs(r1, attribute("decision", "Case", "material", "plastic")),  # b1
        make_obs(r2, attribute("decision", "Case", "material", "rubber")),  # b2
    ]

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    events = [
        {
            "event_id": "e1",
            "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": did,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e2",
            "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": did,
            "action": "resolved",
            "actor": "person:reviewer",
            "note": None,
            "value": "rubber",
            "fingerprint": "plastic|rubber",
        },
    ]
    if with_reopened:
        events.append(
            {
                "event_id": "e3",
                "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": did,
                "action": "reopened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "metal|plastic",
            }
        )
    Ledger = _ledger_class()
    ledger = Ledger(runs=[r1, r2], observations=observations, events=events)
    return ledger, observations


def claim_by_key(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, (key, [field(c, "claim_key") for c in field(detection, "claims")])
    return matches[0]


def test_ac_disc2_007_unstable_echo_and_reopened_resolution():
    ledger, observations = build_ledger(with_reopened=True)
    detection = discrepancy_detector.detect(ledger, {"s": "h"}, now=NOW, repo_root=_repo_root())

    discrepancies = field(detection, "discrepancies")
    unstable = [d for d in discrepancies if field(d, "kind") == "unstable"]
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]
    assert observations[6]["claim_key"] == "entity|person|cy"

    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert observations[1]["claim_key"] not in unstable_keys
    assert observations[4]["claim_key"] not in unstable_keys
    assert observations[9]["claim_key"] not in unstable_keys

    assert observations[10]["claim_key"] == CASE_KEY
    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)

    case_claim = claim_by_key(detection, CASE_KEY)
    assert field(case_claim, "current_value") == "plastic"

    conflicts = [
        d for d in discrepancies
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(conflicts) == 1
    assert field(conflicts[0], "discrepancy_id") == did
    assert field(conflicts[0], "status") == "open"

    new_events = field(detection, "new_events")
    assert [e for e in new_events if field(e, "discrepancy_id") == did] == []


def test_ac_disc2_007_without_reopened_event_resolution_stands():
    ledger, observations = build_ledger(with_reopened=False)
    detection = discrepancy_detector.detect(ledger, {"s": "h"}, now=NOW, repo_root=_repo_root())

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)

    conflicts = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(conflicts) == 1
    assert field(conflicts[0], "discrepancy_id") == did
    assert field(conflicts[0], "status") == "resolved"

    case_claim = claim_by_key(detection, CASE_KEY)
    assert field(case_claim, "current_value") == "rubber"