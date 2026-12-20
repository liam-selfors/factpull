# hotdocs-criterion: sha256:2d034ce6b373ef24fed3c98012db8e9d88617564f25d1b21d950e454f58ded43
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
    gen = _tool_root() / "gen"
    base = gen / "fact-ledger"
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


def _entity_fact(entity_type, entity_name, quote="q", confidence=0.9):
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


def _attribute_fact(entity_type, entity_name, attribute, value, quote="q", confidence=0.9):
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


def test_ac_disc2_008_dropped_claims_after_source_change():
    fl = _load_fact_ledger()

    def make_run(content_hash, pass_no, started_at):
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, "digest-" + content_hash + "-" + str(pass_no))
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "digest-" + content_hash + "-" + str(pass_no),
            "started_at": started_at,
        }

    p0 = make_run("h00", 1, "2026-12-09T08:00:00Z")
    p1 = make_run("h0", 1, "2026-12-09T09:00:00Z")
    p2 = make_run("h0", 2, "2026-12-09T09:00:01Z")
    c1 = make_run("h1", 1, "2026-12-09T10:00:00Z")
    c2 = make_run("h1", 2, "2026-12-09T10:00:01Z")
    runs = [p0, p1, p2, c1, c2]

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    k0 = make_obs(p0, _entity_fact("risk", "Ancient"))
    k1 = make_obs(p1, _entity_fact("risk", "Over budget", quote="point three"))
    k2 = make_obs(p2, _entity_fact("risk", "Over budget", quote="point three"))
    k3 = make_obs(p1, _attribute_fact("risk", "Over budget", "amount", "0.3"))
    k4 = make_obs(p2, _attribute_fact("risk", "Over budget", "amount", "0.3"))
    k5 = make_obs(p1, _entity_fact("decision", "Half seen"))
    k6 = make_obs(p1, _entity_fact("decision", "Kept"))
    k7 = make_obs(p2, _entity_fact("decision", "Kept"))
    k8 = make_obs(c1, _entity_fact("decision", "Kept"))
    k9 = make_obs(c2, _entity_fact("decision", "Kept"))
    k10 = make_obs(c1, _attribute_fact("decision", "Case", "material", "rubber"))
    k11 = make_obs(c2, _attribute_fact("decision", "Case", "material", "plastic"))
    observations = [k0, k1, k2, k3, k4, k5, k6, k7, k8, k9, k10, k11]

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    current = {"s": "h1"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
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
    assert list(field(dropped, "observation_ids")) == [k1["observation_id"], k2["observation_id"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        "Seen in every pass of the previous version of s but in none of the current one. "
        'Check whether "point three" was removed or missed.'
    )