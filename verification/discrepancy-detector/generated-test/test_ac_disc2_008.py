# hotdocs-criterion: sha256:8e2b7e59201e664d169512ee0a67176669fd9daae500634d8ccdc5b31863c5c8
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


def _evidence(quote="q", confidence=0.9):
    return {"source_id": "s", "location": None, "quote": quote, "confidence": confidence}


def _entity(entity_type, name, quote="q"):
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
        "evidence": _evidence(quote),
    }


def _attribute(entity_type, name, attribute, value, quote="q"):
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
        "evidence": _evidence(quote),
    }


def test_ac_disc2_008_dropped_claims_after_new_version():
    fl = _load_fact_ledger()
    root = _tool_root()

    run_specs = [
        ("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        ("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        ("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        ("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        ("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]
    runs = []
    run_ids = {}
    for name, chash, pass_no, started in run_specs:
        digest = "digest-" + name
        rid = fl.run_id("s", chash, "m", "p", pass_no, digest)
        run_ids[name] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": chash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started,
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

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])

    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(root)
    )

    claims = field(detection, "claims")
    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    expected_third = discrepancy_detector.Claim(
        claim_key="entity|risk|over budget",
        kind="entity",
        entity_type="risk",
        entity_name="Over budget",
        subject=None,
        target_name=None,
        current_value="true",
        support=0,
        runs=2,
        first_seen="2026-12-09T09:00:00Z",
        last_seen="2026-12-09T09:00:01Z",
    )
    assert claims[2] == expected_third

    assert field(claims[3], "current_value") == "0.3"
    assert field(claims[3], "support") == 0

    case = claims[1]
    assert field(case, "entity_name") == "Case"
    assert field(case, "current_value") == "plastic"

    discrepancies = field(detection, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert field(dropped, "values") == ["true"]
    assert field(dropped, "observation_ids") == [obs_ids["k1"], obs_ids["k2"]]
    assert field(dropped, "source_ids") == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )