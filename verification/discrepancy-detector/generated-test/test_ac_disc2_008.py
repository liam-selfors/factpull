# hotdocs-criterion: sha256:3226d244b4703fcde204f7b30674f9ef6f2d415cd79ccf329e73f53cee505931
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def _evidence(quote="q"):
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": quote, "confidence": 0.9}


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

    runs = [
        _run("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        _run("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        _run("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        _run("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        _run("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]

    specs = [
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
    ids = {}
    for name, run_id, fact in specs:
        oid = fl.observation_id(run_id, fact)
        ids[name] = oid
        observations.append({
            "observation_id": oid,
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    assert len(set(ids.values())) == len(ids)

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    current = {"s": "h1"}

    detection = discrepancy_detector.detect(ledger, current, now="2026-12-09T11:00:00Z")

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
        "entered": 0,
    }
    assert {k: field(third, k) for k in expected_third} == expected_third
    if hasattr(discrepancy_detector, "Claim"):
        assert third == discrepancy_detector.Claim(
            claim_key="entity|risk|over budget", kind="entity", entity_type="risk",
            entity_name="Over budget", subject=None, target_name=None, current_value="true",
            support=0, runs=2, first_seen="2026-12-09T09:00:00Z", last_seen="2026-12-09T09:00:01Z",
        )

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case = claims[1]
    assert field(case, "entity_name") == "Case"
    assert field(case, "current_value") == "plastic"

    discrepancies = list(field(detection, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [ids["k1"], ids["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )