# hotdocs-criterion: sha256:c85271bcd75a6fe1df1b457ab7d426bb1a533bf3b67ac3f53e2bb6f3e1b49158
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(confidence):
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": confidence}


def _entity(entity_type, name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _attribute(entity_type, name, attribute, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _relationship(entity_type, name, relation, target_type, target_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _run(fl, content_hash, model, prompt_version, pass_no, digest, started_at):
    rid = fl.run_id("s", content_hash, model, prompt_version, pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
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


def _build(include_o8=True):
    fl = _fact_ledger()
    r1 = _run(fl, "h1", "m", "p", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = _run(fl, "h1", "m", "p", 2, "d2", "2026-12-09T10:00:01Z")
    r0 = _run(fl, "h0", "m", "p", 1, "d0", "2026-12-01T10:00:00Z")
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
    ledger = fl.Ledger(runs=[r1, r2, r0], observations=[obs[n] for n in names], events=[])
    keys = {
        "case": fl.claim_key(_attribute("decision", "Case thickness", "value", "2.5 cm")),
        "write": fl.claim_key(_entity("action_item", "Write report")),
        "remove": fl.claim_key(_relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")),
        "yellow": fl.claim_key(_entity("risk", "Yellow")),
    }
    return ledger, obs, keys


def _detect(ledger):
    return discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
    )


def test_ac_disc2_002_discrepancy_kinds_values_and_checks():
    ledger, obs, keys = _build(include_o8=True)
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))

    summary = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert summary == [
        ("value_conflict", "open", keys["case"]),
        ("unstable", "open", keys["write"]),
        ("superseded", "accepted", keys["remove"]),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", field(vc, "claim_key"))
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != keys["yellow"] for d in discs)


def test_ac_disc2_002_without_o8_yellow_is_unstable_not_low_support():
    ledger, obs, keys = _build(include_o8=False)
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))
    yellow = [field(d, "kind") for d in discs if field(d, "claim_key") == keys["yellow"]]
    assert "low_support" not in yellow
    assert "unstable" in yellow