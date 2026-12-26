# hotdocs-criterion: sha256:3905147819fb4a564bb8d9691cd96e5bb7eb78bb3dc8e28ddf28b339565d953e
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


def _fact_ledger():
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


def _entity(entity_type, entity_name, quote="q"):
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
        "evidence": _evidence(quote),
    }


def _attribute(entity_type, entity_name, attribute, value, quote="q"):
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
        "evidence": _evidence(quote),
    }


def test_ac_disc2_008_dropped_claims_and_tied_value_conflict():
    fl = _fact_ledger()

    run_specs = [
        ("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        ("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        ("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        ("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        ("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]
    runs = []
    rid = {}
    for name, chash, pass_no, started in run_specs:
        digest = "digest-" + name
        r = fl.run_id("s", chash, "m", "p", pass_no, digest)
        rid[name] = r
        runs.append({
            "run_id": r,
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
    oid = {}
    for name, run_name, fact in obs_specs:
        r = rid[run_name]
        o = fl.observation_id(r, fact)
        oid[name] = o
        observations.append({
            "observation_id": o,
            "run_id": r,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    assert len(set(oid.values())) == len(oid)

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    current = {"s": "h1"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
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

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case_claim = claims[1]
    assert field(case_claim, "entity_name") == "Case"
    assert field(case_claim, "current_value") == "plastic"

    discrepancies = field(detection, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [oid["k1"], oid["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )