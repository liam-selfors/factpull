# hotdocs-criterion: sha256:917bc3cdc686a21f1f0fa2384dd02ed7e199e721791125471ae0f0923b6beed2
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        gen = None
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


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


EVIDENCE = {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": 0.9}


def entity(entity_type, name):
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
        "evidence": dict(EVIDENCE),
    }


def attribute(entity_type, name, attr, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attr,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(EVIDENCE),
    }


def relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": dict(EVIDENCE),
    }


def make_run(pass_no, started_at):
    digest = "digest" + str(pass_no)
    return {
        "run_id": run_id("s", "h", "m", "p", pass_no, digest),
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
    fact = dict(fact)
    ck = claim_key(fact)
    if extra:
        fact.update(extra)
    obs = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": ck,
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
    observations = [
        make_obs(r1, entity("risk", "Delay")),  # a1
        make_obs(r1, attribute("risk", "Delay", "cost", "5k")),  # a2
        make_obs(r1, relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a3
        make_obs(r2, relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a4
        make_obs(r1, relationship("action_item", "Plan", "raised_by", "person", "Bo")),  # a5
        make_obs(r1, entity("person", "Bo")),  # a6
        make_obs(r1, entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),  # a7
        make_obs(r1, entity("person", "Cyrus")),  # a8
        make_obs(r2, entity("person", "Cyrus")),  # a9
        make_obs(
            r1,
            relationship("action_item", "Plan", "informs", "person", "Cyrus"),
            {"target_key": "entity|person|cy"},
        ),  # a10
        make_obs(r1, attribute("decision", "Case", "material", "plastic")),  # b1
        make_obs(r2, attribute("decision", "Case", "material", "rubber")),  # b2
    ]
    did = sha16("value_conflict|" + CASE_KEY)
    events = [
        {
            "event_id": sha16(did + "|opened|2026-12-09T09:00:00Z"),
            "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": did,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "plastic|rubber",
        },
        {
            "event_id": sha16(did + "|resolved|2026-12-09T09:30:00Z"),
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
                "event_id": sha16(did + "|reopened|2026-12-09T09:45:00Z"),
                "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": did,
                "action": "reopened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "metal|plastic",
            }
        )
    ledger_cls = _ledger_class()
    return ledger_cls(runs=[r1, r2], observations=observations, events=events)


def run_detect(with_reopened):
    ledger = build_ledger(with_reopened)
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")


def case_claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == CASE_KEY]
    assert len(matches) == 1
    return matches[0]


def case_conflict(detection):
    matches = [
        d
        for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(matches) == 1
    return matches[0]


def test_ac_disc2_007_unstable_echo_suppression_and_reopened_resolution():
    detection = run_detect(with_reopened=True)
    discrepancies = field(detection, "discrepancies")

    unstable_keys = [field(d, "claim_key") for d in discrepancies if field(d, "kind") == "unstable"]
    assert unstable_keys == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    for echoed in (
        "attribute|risk|delay|cost",
        "relationship|action_item|plan|raised_by|person|bo",
        "relationship|action_item|plan|informs|person|cyrus",
    ):
        assert echoed not in unstable_keys

    assert field(case_claim(detection), "current_value") == "plastic"
    conflict = case_conflict(detection)
    assert field(conflict, "status") == "open"

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    assert did == sha16("value_conflict|" + CASE_KEY)
    assert field(conflict, "discrepancy_id") == did
    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == did] == []


def test_ac_disc2_007_without_reopened_resolution_holds():
    detection = run_detect(with_reopened=False)
    assert field(case_conflict(detection), "status") == "resolved"
    assert field(case_claim(detection), "current_value") == "rubber"