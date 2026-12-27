# hotdocs-criterion: sha256:512ea809ca6e26e35aa5b5825937096c58dcee86751d844ade7c602fa3947ff5
import dataclasses
import hashlib
import importlib.util
import json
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


# Documented fact-ledger key functions, computed here from its interface text.

def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        here = None
    candidates = []
    if here is not None:
        candidates.extend(p for p in here.parents if p.name == "gen")
    candidates.append(Path(os.getcwd()) / "gen")
    for c in candidates:
        if (c / "fact-ledger").is_dir():
            return c
    return None


def _ledger_class():
    gen = _find_gen()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _LocalLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None) and \
                os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            module = existing
        else:
            module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


def _make_ledger(runs, observations, events):
    cls = _ledger_class()
    return cls(runs=runs, observations=observations, events=events)


def _run(source_id, content_hash, pass_no, started_at, model="m", prompt_version="p"):
    digest = "d" + str(pass_no) + content_hash
    return {
        "run_id": run_id(source_id, content_hash, model, prompt_version, pass_no, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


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


def _rel(name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(),
    }


def _obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(include_o8=True):
    r1 = _run("s", "h1", 1, "2026-12-09T10:00:00Z")
    r2 = _run("s", "h1", 2, "2026-12-09T10:00:01Z")
    r0 = _run("s", "h0", 1, "2026-12-01T10:00:00Z")
    o = {}
    o["o0"] = _obs(r0, _attr("Case thickness", "3 cm"))
    o["o1"] = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o["o2"] = _obs(r2, _attr("case thickness", "2.5 cm"))
    o["o3"] = _obs(r1, _entity("action_item", "Write report"))
    o["o4"] = _obs(r1, _attr("Case thickness", "2 cm"))
    o["o5"] = _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o6"] = _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o7"] = _obs(r1, _entity("risk", "Yellow", 0.6))
    o["o8"] = _obs(r2, _entity("risk", "Yellow", 0.6))
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"] + (["o8"] if include_o8 else [])
    observations = [o[n] for n in names]
    ledger = _make_ledger([r1, r2, r0], observations, [])
    return ledger, o


def _detect(ledger):
    return discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")


def _ref_id(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


def test_discrepancies_kinds_statuses_and_fields():
    ledger, o = _build()
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))

    ct_key = claim_key(_attr("Case thickness", "x"))
    wr_key = claim_key(_entity("action_item", "Write report"))
    lcd_key = claim_key(_rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    yellow_key = claim_key(_entity("risk", "Yellow"))

    got = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert got == [
        ("value_conflict", "open", ct_key),
        ("unstable", "open", wr_key),
        ("superseded", "accepted", lcd_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        o["o1"]["observation_id"],
        o["o2"]["observation_id"],
        o["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", ct_key)
    assert field(vc, "discrepancy_id") == _ref_id("value_conflict", ct_key)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != yellow_key for d in discs)


def test_yellow_single_observation_is_unstable_not_low_support():
    ledger, _ = _build(include_o8=False)
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))
    yellow_key = claim_key(_entity("risk", "Yellow"))

    yellow = [d for d in discs if field(d, "claim_key") == yellow_key]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert [field(d, "kind") for d in yellow] == ["unstable"]