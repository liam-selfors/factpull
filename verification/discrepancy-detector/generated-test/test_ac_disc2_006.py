# hotdocs-criterion: sha256:b02811bd9f220220c4821c7a55c54bfaa76570c268a4b38c8858d959ac95a2a8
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


def _tool_root():
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen").parent


def _fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    if not base.is_dir():
        base = _tool_root() / "gen" / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _norm(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _norm(fact["entity_name"]),
            _norm(fact["relation"]),
            fact["target_type"],
            _norm(fact["target_name"]),
        ]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _run(source_id, content_hash, pass_no, started_at):
    digest = "d-" + source_id + "-" + str(pass_no)
    return {
        "run_id": _run_id(source_id, content_hash, "m", "p", pass_no, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _evidence(source_id, quote, confidence):
    return {
        "source_id": source_id,
        "location": {"start": 0, "end": len(quote)},
        "quote": quote,
        "confidence": confidence,
    }


def _entity(entity_type, name, source_id, quote="q", confidence=0.9):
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
        "evidence": _evidence(source_id, quote, confidence),
    }


def _attribute(entity_type, name, attribute, value, source_id, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, quote, confidence),
    }


def _relationship(entity_type, name, relation, target_type, target_name, source_id, quote="q", confidence=0.9):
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
        "evidence": _evidence(source_id, quote, confidence),
    }


def _observation(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_006_low_support_only_for_single_weak_sighting():
    repo_root = str(_tool_root())
    fl = _fact_ledger(repo_root)

    r1 = _run("s", "h", 1, "2026-12-09T10:00:00Z")
    r2 = _run("s", "h", 2, "2026-12-09T10:00:01Z")
    ru = _run("u", "hu", 1, "2026-12-09T10:00:00Z")

    p1 = _observation(r1, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p2 = _observation(r2, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p3 = _observation(r1, _entity("decision", "Ship", "s", quote="Ada said ship"))
    p4 = _observation(r2, _entity("decision", "Ship", "s", quote="ship it"))
    p5 = _observation(r1, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    p6 = _observation(r2, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    q1 = _observation(ru, _entity("risk", "Weak", "u", quote="w", confidence=0.6))
    q2 = _observation(ru, _entity("risk", "Strong", "u", confidence=0.9))

    ledger = fl.Ledger(
        runs=[r1, r2, ru],
        observations=[p1, p2, p3, p4, p5, p6, q1, q2],
        events=[],
    )
    current = {"s": "h", "u": "hu"}

    detection = discrepancy_detector.detect(ledger, current, now="2026-12-09T11:00:00Z", repo_root=repo_root)

    expected_id = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")
    assert expected_id == hashlib.sha256("low_support|entity|risk|weak".encode("utf-8")).hexdigest()[:16]

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 1, discrepancies
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_id
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == 'One weak sighting (confidence 0.6). Confirm "w" in u.'
    assert field(d, "opened_at") == "2026-12-09T11:00:00Z"

    key = "attribute|decision|case|thickness"
    matching = [v for v in field(detection, "values") if field(v, "claim_key") == key]
    assert len(matching) == 1, matching
    cv = matching[0]
    assert field(cv, "claim_key") == key
    assert field(cv, "value") == "3 cm"
    assert field(cv, "observations") == 2
    assert field(cv, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(cv, "last_seen") == "2026-12-09T10:00:01Z"

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1, new_events
    event = new_events[0]
    assert field(event, "action") == "opened"
    assert field(event, "discrepancy_id") == expected_id