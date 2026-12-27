# hotdocs-criterion: sha256:df77999a2f9c1bf73c63f48a0c39669b8ada86cad9633713dc025a5955890707
import importlib.util
import os
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _repo_root():
    return str(_gen_dir().parent)


ETYPE = "decision"
STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + run_id,
        "started_at": STARTED,
    }


def _evidence(source_id, start):
    return {
        "source_id": source_id,
        "location": None if start is None else {"start": start},
        "quote": "q",
        "confidence": 0.9,
    }


def _attr(name, attribute, value, source_id, start=None):
    return {
        "kind": "attribute",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, start),
    }


def _rel(name, relation, target, source_id, start=None):
    return {
        "kind": "relationship",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": ETYPE,
        "target_name": target,
        "relation": relation,
        "evidence": _evidence(source_id, start),
    }


def _entity(name, source_id, start=None):
    return {
        "kind": "entity",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, start),
    }


def _entity_key(fl, name):
    return fl.claim_key({"kind": "entity", "entity_type": ETYPE, "entity_name": name})


def _build(fl, include_o6=True, with_entities=False):
    runs = [
        _run("r1", "s", "h1"),
        _run("r2", "t", "h2"),
        _run("r3", "u", "h3"),
        _run("r4", "m", "h4"),
        _run("r5", "d", "h5"),
    ]
    items = []
    items.append(("o1", "r1", _attr("Budget", "amount", "$4MM", "s", 100), None))
    items.append(("o2", "r1", _attr("Budget", "amount", "$5MM", "s", 900), None))
    items.append(("o3", "r2", _attr("Raptor approval", "date", "2000-05", "t"), None))
    items.append(("o4", "r3", _attr("Raptor approval", "date", "May 2000", "u"), None))
    if with_entities:
        items.append(("o9", "r4", _entity("Advanced chip", "m"), None))
    items.append(("o5", "r4", _attr("Advanced chip", "chip", "advanced chip", "m", 50), "K"))
    if include_o6:
        items.append(("o6", "r4", _rel("Regular chip", "supersedes", "Advanced chip", "m", 400), None))
    if with_entities:
        items.append(("o8", "r5", _entity("Chip", "d"), None))
    items.append(("o7", "r5", _attr("Chip", "chip", "regular chip", "d"), "K"))
    observations = []
    for oid, rid, fact, key in items:
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": key if key is not None else fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _claim_by(det, pred):
    found = [c for c in field(det, "claims") if pred(c)]
    assert len(found) == 1, found
    return found[0]


def _discs(det, claim_key, kind):
    return [d for d in field(det, "discrepancies")
            if field(d, "claim_key") == claim_key and field(d, "kind") == kind]


def test_ac_disc2_012_retired_and_canonical_values():
    fl = _fact_ledger()
    ledger = _build(fl)
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=_repo_root())

    kinds = [field(d, "kind") for d in field(det, "discrepancies")]
    assert "value_conflict" not in kinds

    budget = _claim_by(det, lambda c: field(c, "kind") == "attribute" and field(c, "entity_name") == "Budget")
    assert field(budget, "current_value") == "$5mm"
    sup = _discs(det, field(budget, "claim_key"), "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds.")

    raptor = _claim_by(det, lambda c: field(c, "kind") == "attribute"
                       and field(c, "entity_name") == "Raptor approval")
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == field(raptor, "claim_key")]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = _claim_by(det, lambda c: field(c, "claim_key") == "K")
    assert field(k, "current_value") == "regular chip"
    ksup = _discs(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds.")

    rel = _claim_by(det, lambda c: field(c, "kind") == "relationship"
                    and field(c, "entity_name") == "Regular chip")
    rsup = _discs(det, field(rel, "claim_key"), "superseded")
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_ac_disc2_012_without_supersedes_conflicts():
    fl = _fact_ledger()
    ledger = _build(fl, include_o6=False)
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=_repo_root())

    vc = _discs(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    k = _claim_by(det, lambda c: field(c, "claim_key") == "K")
    assert field(k, "current_value") == "advanced chip"


def test_ac_disc2_012_contradictions_with_retired_side_dropped():
    fl = _fact_ledger()
    ledger = _build(fl, include_o6=True, with_entities=True)
    chip = _entity_key(fl, "Chip")
    advanced = _entity_key(fl, "Advanced chip")
    contradictions = [["K", chip], [advanced, chip]]
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW,
                                      contradictions=contradictions, repo_root=_repo_root())
    kinds = [field(d, "kind") for d in field(det, "discrepancies")]
    assert "contradiction" not in kinds