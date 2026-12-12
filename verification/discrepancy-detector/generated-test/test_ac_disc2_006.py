# hotdocs-criterion: sha256:aa9a837c13889631ecab892f05131c12cb01f378936d16c499aeb5a0c1156824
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
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents
        if p.name == "gen"
    )
    return gen.parent


def _load_fact_ledger(root):
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(source_id, quote, confidence):
    return {
        "source_id": source_id,
        "location": {"start": 0, "end": 1},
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


def _relationship(entity_type, name, relation, target_type, target_name, source_id,
                  quote="q", confidence=0.9):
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


def test_ac_disc2_006_low_support_only_for_single_weak_sighting():
    root = _tool_root()
    fl = _load_fact_ledger(root)

    def make_run(source_id, content_hash, pass_no, started_at, digest):
        rid = fl.run_id(source_id, content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started_at,
        }

    r1 = make_run("s", "h", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("s", "h", 2, "2026-12-09T10:00:01Z", "d2")
    ru = make_run("u", "hu", 1, "2026-12-09T10:00:00Z", "du")

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    p1 = make_obs(r1, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p2 = make_obs(r2, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p3 = make_obs(r1, _entity("decision", "Ship", "s", quote="Ada said ship"))
    p4 = make_obs(r2, _entity("decision", "Ship", "s", quote="ship it"))
    p5 = make_obs(r1, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    p6 = make_obs(r2, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    q1 = make_obs(ru, _entity("risk", "Weak", "u", quote="w", confidence=0.6))
    q2 = make_obs(ru, _entity("risk", "Strong", "u", confidence=0.9))

    assert q1["claim_key"] == "entity|risk|weak"
    assert p5["claim_key"] == "attribute|decision|case|thickness"

    ledger = fl.Ledger(
        runs=[r1, r2, ru],
        observations=[p1, p2, p3, p4, p5, p6, q1, q2],
        events=[],
    )
    current = {"s": "h", "u": "hu"}
    now = "2026-12-09T11:00:00Z"

    detection = discrepancy_detector.detect(
        ledger, current, now=now, repo_root=str(root)
    )

    did = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")
    expected = discrepancy_detector.Discrepancy(
        discrepancy_id=did,
        kind="low_support",
        claim_key="entity|risk|weak",
        status="open",
        values=["true"],
        observation_ids=[q1["observation_id"]],
        source_ids=["u"],
        suggested_check='One weak sighting (confidence 0.6). Confirm "w" in u.',
        opened_at=now,
    )
    assert list(field(detection, "discrepancies")) == [expected]

    values = list(field(detection, "values"))
    matching = [
        v for v in values
        if field(v, "claim_key") == "attribute|decision|case|thickness"
    ]
    assert matching == [
        discrepancy_detector.ClaimValue(
            claim_key="attribute|decision|case|thickness",
            value="3 cm",
            observations=2,
            first_seen="2026-12-09T10:00:00Z",
            last_seen="2026-12-09T10:00:01Z",
        )
    ]

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    event = new_events[0]
    assert field(event, "action") == "opened"
    assert field(event, "discrepancy_id") == did