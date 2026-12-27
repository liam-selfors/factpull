# hotdocs-criterion: sha256:7fa264593079929b41fdc1b318ef20629b4e0022fa47544d439334a07bba97a0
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


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is not None:
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if path.is_file():
            existing = sys.modules.get("fact_ledger")
            try:
                if existing is not None and getattr(existing, "__file__", None) and \
                        Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except Exception:
                pass
            try:
                return load_module(str(path), "fact_ledger").Ledger
            except Exception:
                pass
    return _FallbackLedger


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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


MODEL = "m"
PROMPT = "p"


def _run(pass_no, started_at):
    digest = "d" + str(pass_no)
    return {
        "run_id": _run_id("s", "h", MODEL, PROMPT, pass_no, digest),
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": MODEL,
        "prompt_version": PROMPT,
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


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


def _obs(run, fact, extra=None):
    if extra:
        fact = dict(fact)
        fact.update(extra)
    obs = {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if extra:
        obs.update(extra)
    return obs


CASE_KEY = "attribute|decision|case|material"


def _vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)


def _build(with_reopened):
    r1 = _run(1, "2026-12-09T10:00:00Z")
    r2 = _run(2, "2026-12-09T10:00:01Z")
    observations = [
        _obs(r1, _entity("risk", "Delay")),  # a1
        _obs(r1, _attribute("risk", "Delay", "cost", "5k")),  # a2
        _obs(r1, _relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a3
        _obs(r2, _relationship("action_item", "Plan", "owned_by", "person", "Ada")),  # a4
        _obs(r1, _relationship("action_item", "Plan", "raised_by", "person", "Bo")),  # a5
        _obs(r1, _entity("person", "Bo")),  # a6
        _obs(r1, _entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),  # a7
        _obs(r1, _entity("person", "Cyrus")),  # a8
        _obs(r2, _entity("person", "Cyrus")),  # a9
        _obs(r1, _relationship("action_item", "Plan", "informs", "person", "Cyrus"),
             {"target_key": "entity|person|cy"}),  # a10
        _obs(r1, _attribute("decision", "Case", "material", "plastic")),  # b1
        _obs(r2, _attribute("decision", "Case", "material", "rubber")),  # b2
    ]
    vc = _vc_id()
    events = [
        {
            "event_id": "e000000000000001", "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": vc, "action": "opened", "actor": "rule:detector",
            "note": None, "value": None, "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e000000000000002", "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": vc, "action": "resolved", "actor": "person:reviewer",
            "note": None, "value": "rubber", "fingerprint": "plastic|rubber",
        },
    ]
    if with_reopened:
        events.append({
            "event_id": "e000000000000003", "at": "2026-12-09T09:45:00Z",
            "discrepancy_id": vc, "action": "reopened", "actor": "rule:detector",
            "note": None, "value": None, "fingerprint": "metal|plastic",
        })
    ledger_cls = _ledger_class()
    return ledger_cls(runs=[r1, r2], observations=observations, events=events)


def _detect(ledger):
    gen = _gen_dir()
    if gen is not None:
        return discrepancy_detector.detect(
            ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(gen.parent)
        )
    return discrepancy_detector.detect(ledger, {"s": "h"}, now="2026-12-09T11:00:00Z")


def _claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert found, "no claim " + key
    return found[0]


def _vc(detection):
    found = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(found) == 1
    return found[0]


def test_ac_disc2_007_unstable_echoes_and_reopened_resolution():
    detection = _detect(_build(with_reopened=True))

    unstable = [
        field(d, "claim_key") for d in field(detection, "discrepancies")
        if field(d, "kind") == "unstable"
    ]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    a2_key = _claim_key(_attribute("risk", "Delay", "cost", "5k"))
    a5_key = _claim_key(_relationship("action_item", "Plan", "raised_by", "person", "Bo"))
    a10_key = _claim_key(_relationship("action_item", "Plan", "informs", "person", "Cyrus"))
    for key in (a2_key, a5_key, a10_key):
        assert key not in unstable

    assert field(_claim(detection, CASE_KEY), "current_value") == "plastic"
    assert field(_vc(detection), "status") == "open"
    vc = _vc_id()
    assert [
        e for e in field(detection, "new_events") if field(e, "discrepancy_id") == vc
    ] == []


def test_ac_disc2_007_without_reopened_event_resolution_holds():
    detection = _detect(_build(with_reopened=False))
    assert field(_vc(detection), "status") == "resolved"
    assert field(_claim(detection, CASE_KEY), "current_value") == "rubber"