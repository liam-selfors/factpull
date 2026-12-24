# hotdocs-criterion: sha256:d86231d05a849ab73c40fd27a2109fa54808cf5a774e0d2a1764ff2e023c0b5f
import hashlib
import importlib.util
import sys
import types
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
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    return next((p for p in here.parents if p.name == "gen"), None)


def _fact_ledger():
    try:
        gen = _gen_dir()
        if gen is None:
            return None
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return None
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing
            except OSError:
                pass
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


def make_ledger(runs, observations, events):
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return types.SimpleNamespace(runs=runs, observations=observations, events=events)


def normalize(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def claim_key(fact):
    k = fact["kind"]
    if k == "entity":
        return "|".join(["entity", fact["entity_type"], normalize(fact["entity_name"])])
    if k == "attribute":
        return "|".join(["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                         normalize(fact["attribute"])])
    return "|".join(["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                     normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])])


def did(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


def evidence(conf=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": conf}


def entity(etype, name, conf=0.9):
    return {"kind": "entity", "entity_type": etype, "entity_name": name, "attribute": None,
            "value": None, "value_type": None, "target_type": None, "target_name": None,
            "relation": None, "evidence": evidence(conf)}


def attribute(etype, name, attr, value):
    return {"kind": "attribute", "entity_type": etype, "entity_name": name, "attribute": attr,
            "value": value, "value_type": "string", "target_type": None, "target_name": None,
            "relation": None, "evidence": evidence()}


def relationship(etype, name, relation, ttype, tname):
    return {"kind": "relationship", "entity_type": etype, "entity_name": name, "attribute": None,
            "value": None, "value_type": None, "target_type": ttype, "target_name": tname,
            "relation": relation, "evidence": evidence()}


def run(rid, content_hash, pass_no, started_at):
    return {"run_id": rid, "kind": "extract", "source_id": "s", "content_hash": content_hash,
            "model": "m", "prompt_version": "p", "pass_no": pass_no,
            "output_digest": "d-" + rid, "started_at": started_at}


def obs(oid, rid, fact):
    return {"observation_id": oid, "run_id": rid, "claim_key": claim_key(fact), "fact": fact,
            "message_id": None}


def runs():
    return [
        run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]


def observations(include_o8=True):
    result = [
        obs("o0", "r0", attribute("decision", "Case thickness", "value", "3 cm")),
        obs("o1", "r1", attribute("decision", "Case thickness", "value", "2.5 cm")),
        obs("o2", "r2", attribute("decision", "case thickness", "value", "2.5 cm")),
        obs("o3", "r1", entity("action_item", "Write report")),
        obs("o4", "r1", attribute("decision", "Case thickness", "value", "2 cm")),
        obs("o5", "r1", relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")),
        obs("o6", "r2", relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")),
        obs("o7", "r1", entity("risk", "Yellow", 0.6)),
    ]
    if include_o8:
        result.append(obs("o8", "r2", entity("risk", "Yellow", 0.6)))
    return result


CASE_KEY = claim_key(attribute("decision", "Case thickness", "value", "x"))
WRITE_KEY = claim_key(entity("action_item", "Write report"))
LCD_KEY = claim_key(relationship("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
YELLOW_KEY = claim_key(entity("risk", "Yellow"))


def run_detect(include_o8=True):
    ledger = make_ledger(runs(), observations(include_o8), [])
    return discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")


def test_ac_disc2_002_discrepancy_kinds_and_details():
    detection = run_detect(True)
    discs = list(field(detection, "discrepancies"))
    summary = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert summary == [
        ("value_conflict", "open", CASE_KEY),
        ("unstable", "open", WRITE_KEY),
        ("superseded", "accepted", LCD_KEY),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == ["o1", "o2", "o4"]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == did("value_conflict", CASE_KEY)
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != YELLOW_KEY for d in discs)


def test_ac_disc2_002_unstable_single_observation_not_low_support():
    detection = run_detect(False)
    discs = list(field(detection, "discrepancies"))
    yellow = [field(d, "kind") for d in discs if field(d, "claim_key") == YELLOW_KEY]
    assert "low_support" not in yellow
    assert yellow == ["unstable"]