# hotdocs-criterion: sha256:270d2f0da0101ba8edd531a35d2ec05a19764c277325a7afd6b63c652df874c1
import hashlib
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


def _fact_ledger():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attribute(entity_type, entity_name, attribute, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _entity(entity_type, entity_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _relationship(entity_type, entity_name, relation, target_type, target_name, confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(confidence),
    }


def _run(fl, content_hash, pass_no, digest, started_at):
    rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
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


def _build(fl, include_o8=True):
    r0 = _run(fl, "h0", 1, "d0", "2026-12-01T10:00:00Z")
    r1 = _run(fl, "h1", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = _run(fl, "h1", 2, "d2", "2026-12-09T10:00:01Z")
    obs = {
        "o0": _obs(fl, r0, _attribute("decision", "Case thickness", "value", "3 cm")),
        "o1": _obs(fl, r1, _attribute("decision", "Case thickness", "value", "2.5 cm")),
        "o2": _obs(fl, r2, _attribute("decision", "case thickness", "value", "2.5 cm")),
        "o3": _obs(fl, r1, _entity("action_item", "Write report")),
        "o4": _obs(fl, r1, _attribute("decision", "Case thickness", "value", "2 cm")),
        "o5": _obs(fl, r1, _relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o6": _obs(fl, r2, _relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o7": _obs(fl, r1, _entity("risk", "Yellow", 0.6)),
        "o8": _obs(fl, r2, _entity("risk", "Yellow", 0.6)),
    }
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        names.append("o8")
    ledger = fl.Ledger(runs=[r0, r1, r2], observations=[obs[n] for n in names], events=[])
    return ledger, obs


def _spec_id(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


def test_ac_disc2_002_kinds_values_and_checks(tmp_path):
    fl = _fact_ledger()
    ledger, obs = _build(fl, include_o8=True)
    result = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )
    discs = list(field(result, "discrepancies"))

    case_key = obs["o1"]["claim_key"]
    write_key = obs["o3"]["claim_key"]
    lcd_key = obs["o5"]["claim_key"]
    yellow_key = obs["o7"]["claim_key"]

    got = [
        (field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs
    ]
    assert got == [
        ("value_conflict", "open", case_key),
        ("unstable", "open", write_key),
        ("superseded", "accepted", lcd_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", case_key)
    assert field(vc, "discrepancy_id") == _spec_id("value_conflict", case_key)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != yellow_key for d in discs)


def test_ac_disc2_002_without_o8_no_low_support(tmp_path):
    fl = _fact_ledger()
    ledger, obs = _build(fl, include_o8=False)
    result = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )
    discs = list(field(result, "discrepancies"))
    yellow_key = obs["o7"]["claim_key"]
    yellow = [field(d, "kind") for d in discs if field(d, "claim_key") == yellow_key]
    assert "low_support" not in yellow
    assert "unstable" in yellow