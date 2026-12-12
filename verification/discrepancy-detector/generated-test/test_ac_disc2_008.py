# hotdocs-criterion: sha256:318c108bae61f1fc1fd5893da0660fbc2667d2416bdd5f76135c395e1896fdcc
import importlib.util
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


def _gen_dir():
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _entity(entity_type, entity_name, quote="q", confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def _attribute(entity_type, entity_name, attribute, value, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def test_ac_disc2_008_dropped_claims_and_previous_version():
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    run_specs = [
        ("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        ("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        ("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        ("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        ("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]
    runs = []
    run_ids = {}
    for name, content_hash, pass_no, started_at in run_specs:
        digest = "digest-" + name
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
        run_ids[name] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started_at,
        })

    obs_specs = [
        ("k0", "p0", _entity("risk", "Ancient")),
        ("k1", "p1", _entity("risk", "Over budget", quote="point three")),
        ("k2", "p2", _entity("risk", "Over budget", quote="point three")),
        ("k3", "p1", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k4", "p2", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k5", "p1", _entity("decision", "Half seen")),
        ("k6", "p1", _entity("decision", "Kept")),
        ("k7", "p2", _entity("decision", "Kept")),
        ("k8", "c1", _entity("decision", "Kept")),
        ("k9", "c2", _entity("decision", "Kept")),
        ("k10", "c1", _attribute("decision", "Case", "material", "rubber")),
        ("k11", "c2", _attribute("decision", "Case", "material", "plastic")),
    ]
    observations = []
    obs_ids = {}
    for name, run_name, fact in obs_specs:
        rid = run_ids[run_name]
        oid = fl.observation_id(rid, fact)
        obs_ids[name] = oid
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    assert len(set(obs_ids.values())) == len(obs_ids)

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    current = {"s": "h1"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T11:00:00Z", repo_root=repo_root
    )

    claims = list(field(detection, "claims"))
    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    third = claims[2]
    expected_third = {
        "claim_key": "entity|risk|over budget",
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": "Over budget",
        "subject": None,
        "target_name": None,
        "current_value": "true",
        "support": 0,
        "runs": 2,
        "first_seen": "2026-12-09T09:00:00Z",
        "last_seen": "2026-12-09T09:00:01Z",
    }
    for name, value in expected_third.items():
        assert field(third, name) == value, name
    assert third == discrepancy_detector.Claim(**expected_third)

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case_claim = claims[1]
    assert field(case_claim, "entity_name") == "Case"
    assert field(case_claim, "current_value") == "plastic"

    discrepancies = list(field(detection, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [obs_ids["k1"], obs_ids["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )