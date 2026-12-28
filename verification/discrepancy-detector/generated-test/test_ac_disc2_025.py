# hotdocs-criterion: sha256:dbe54fab7bd601a5972c0b53269865964089ee6a1e2f06c99cb570c2b0cc10fe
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


def _gen_dir():
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    gen = _gen_dir()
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


def _fact(attribute, value, confidence):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Lighthouse",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "a.eml",
            "location": None,
            "quote": "q",
            "confidence": confidence,
        },
    }


def test_ac_disc2_025_entered_claims_are_confirmed_not_unstable():
    fact_ledger = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    runs = [
        {
            "run_id": "r1",
            "kind": "extraction",
            "source_id": "a.eml",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d1",
            "started_at": "2026-12-20T10:00:00Z",
        },
        {
            "run_id": "r2",
            "kind": "extraction",
            "source_id": "a.eml",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 2,
            "output_digest": "d2",
            "started_at": "2026-12-20T10:00:00Z",
        },
        {
            "run_id": "correction:x3",
            "kind": "correction",
            "source_id": "a.eml",
            "content_hash": "ha",
            "model": "correction",
            "prompt_version": "correction",
            "pass_no": 1,
            "output_digest": "dx3",
            "started_at": "2026-12-20T10:30:00Z",
        },
    ]

    def obs(oid, run, attribute, value, confidence, entered_by=None):
        fact = _fact(attribute, value, confidence)
        record = {
            "observation_id": oid,
            "run_id": run,
            "claim_key": fact_ledger.claim_key(fact),
            "fact": fact,
            "message_id": "m1",
        }
        if entered_by is not None:
            record["entered_by"] = entered_by
        return record

    observations = [
        obs("o1", "r1", "budget", "48000", 0.9),
        obs("o2", "r2", "budget", "48000", 0.9),
        obs("o3", "r1", "deadline", "2027-03-31", 0.9),
        obs("o4", "r1", "owner", "Mina", 0.9),
        obs("o5", "correction:x3", "owner", "Mina", 1.0, entered_by="person:ann"),
        obs("o6", "correction:x3", "sponsor", "Dana", 1.0, entered_by="person:ann"),
    ]

    ledger = fact_ledger.Ledger(runs=runs, observations=observations, events=[])

    detection = discrepancy_detector.detect(
        ledger,
        {"a.eml": "ha"},
        now="2026-12-20T11:00:00Z",
        repo_root=repo_root,
    )

    claims = {field(c, "claim_key"): c for c in field(detection, "claims")}
    discs = list(field(detection, "discrepancies"))

    def kinds_for(key):
        return [field(d, "kind") for d in discs if field(d, "claim_key") == key]

    deadline = "attribute|project|lighthouse|deadline"
    sponsor = "attribute|project|lighthouse|sponsor"
    owner = "attribute|project|lighthouse|owner"
    budget = "attribute|project|lighthouse|budget"

    for key in (deadline, sponsor, owner, budget):
        assert key in claims, key

    # deadline: support 1, runs 2, entered 0 -> unstable
    assert field(claims[deadline], "support") == 1
    assert field(claims[deadline], "runs") == 2
    assert field(claims[deadline], "entered") == 0
    assert "unstable" in kinds_for(deadline)

    # sponsor: support 1, runs 2, entered 1 -> no discrepancy
    assert field(claims[sponsor], "support") == 1
    assert field(claims[sponsor], "runs") == 2
    assert field(claims[sponsor], "entered") == 1
    assert kinds_for(sponsor) == []

    # owner: runs 2, entered 1 -> no unstable
    assert field(claims[owner], "runs") == 2
    assert field(claims[owner], "entered") == 1
    assert "unstable" not in kinds_for(owner)

    # budget: no discrepancy
    assert kinds_for(budget) == []