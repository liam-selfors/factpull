# hotdocs-criterion: sha256:2cd9699a6a4a87c5fa4e5946fc54681a58f6af519b8cb9fe468ebcfec15cb772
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


NOW = "2026-12-09T11:00:00Z"


def _evidence(source_id, quote, confidence):
    return {"source_id": source_id, "location": None, "quote": quote, "confidence": confidence}


def _relationship(source_id, quote="q", confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "action_item",
        "entity_name": "Report",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "person",
        "target_name": "Ada",
        "relation": "owned_by",
        "evidence": _evidence(source_id, quote, confidence),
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


def _attribute(source_id, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case",
        "attribute": "thickness",
        "value": "3 cm",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, quote, confidence),
    }


def _run(fl, source_id, content_hash, pass_no, started_at, digest):
    return {
        "run_id": fl.run_id(source_id, content_hash, "m", "p", pass_no, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_006_low_support_only_and_attribute_value():
    fl = _load_fact_ledger()

    r1 = _run(fl, "s", "h", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run(fl, "s", "h", 2, "2026-12-09T10:00:01Z", "d2")
    ru = _run(fl, "u", "hu", 1, "2026-12-09T10:00:00Z", "du")

    p1 = _obs(fl, r1, _relationship("s"))
    p2 = _obs(fl, r2, _relationship("s"))
    p3 = _obs(fl, r1, _entity("decision", "Ship", "s", quote="Ada said ship"))
    p4 = _obs(fl, r2, _entity("decision", "Ship", "s", quote="ship it"))
    p5 = _obs(fl, r1, _attribute("s"))
    p6 = _obs(fl, r2, _attribute("s"))
    q1 = _obs(fl, ru, _entity("risk", "Weak", "u", quote="w", confidence=0.6))
    q2 = _obs(fl, ru, _entity("risk", "Strong", "u", quote="q", confidence=0.9))

    ledger = fl.Ledger(
        runs=[r1, r2, ru],
        observations=[p1, p2, p3, p4, p5, p6, q1, q2],
        events=[],
    )
    current = {"s": "h", "u": "hu"}

    detection = discrepancy_detector.detect(
        ledger, current, now=NOW, repo_root=str(_tool_root())
    )

    expected_id = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 1
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_id
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == 'One weak sighting (confidence 0.6). Confirm "w" in u.'
    assert field(d, "opened_at") == NOW

    values = [
        v for v in field(detection, "values")
        if field(v, "claim_key") == "attribute|decision|case|thickness"
    ]
    assert len(values) == 1
    v = values[0]
    assert field(v, "claim_key") == "attribute|decision|case|thickness"
    assert field(v, "value") == "3 cm"
    assert field(v, "observations") == 2
    assert field(v, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(v, "last_seen") == "2026-12-09T10:00:01Z"

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    e = new_events[0]
    assert field(e, "action") == "opened"
    assert field(e, "discrepancy_id") == expected_id
    assert field(e, "at") == NOW