# hotdocs-criterion: sha256:8f3fe1aed2972e308adaa5cc8cc86a4c07293525be3adccf2167aeb81d83adf6
import dataclasses
import hashlib
import importlib.util
import json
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


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _h16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    try:
        parents = Path(discrepancy_detector.__file__).resolve().parents
    except Exception:
        return None
    for p in parents:
        if p.name == "gen":
            base = p / "fact-ledger"
            flat = base / "fact_ledger.py"
            if flat.is_file():
                return flat
            pkg = base / "fact_ledger" / "__init__.py"
            if pkg.is_file():
                return pkg
            return None
    return None


def _ledger_class():
    path = _find_fact_ledger_path()
    if path is None:
        return _LocalLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _LocalLedger)
        except OSError:
            pass
    try:
        module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


def _evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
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


def _rel(confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": _evidence(confidence),
    }


def _run(content_hash, pass_no, digest, started_at):
    rid = run_id("s", content_hash, "m", "p", pass_no, digest)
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


def _obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(include_o8=True):
    r1 = _run("h1", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = _run("h1", 2, "d2", "2026-12-09T10:00:01Z")
    r0 = _run("h0", 1, "d0", "2026-12-01T10:00:00Z")
    o = {}
    o["o0"] = _obs(r0, _attr("Case thickness", "3 cm"))
    o["o1"] = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o["o2"] = _obs(r2, _attr("case thickness", "2.5 cm"))
    o["o3"] = _obs(r1, _entity("action_item", "Write report"))
    o["o4"] = _obs(r1, _attr("Case thickness", "2 cm"))
    o["o5"] = _obs(r1, _rel())
    o["o6"] = _obs(r2, _rel())
    o["o7"] = _obs(r1, _entity("risk", "Yellow", 0.6))
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        o["o8"] = _obs(r2, _entity("risk", "Yellow", 0.6))
        names.append("o8")
    Ledger = _ledger_class()
    ledger = Ledger(runs=[r1, r2, r0], observations=[o[n] for n in names], events=[])
    return ledger, o


CASE_KEY = claim_key(_attr("Case thickness", "x"))
WRITE_KEY = claim_key(_entity("action_item", "Write report"))
LCD_KEY = claim_key(_rel())
YELLOW_KEY = claim_key(_entity("risk", "Yellow"))


def _detect(ledger, repo_root):
    return discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )


def test_ac_disc2_002_kinds_values_and_checks(tmp_path):
    ledger, o = _build()
    result = _detect(ledger, tmp_path)
    discs = list(field(result, "discrepancies"))

    triples = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert triples == [
        ("value_conflict", "open", CASE_KEY),
        ("unstable", "open", WRITE_KEY),
        ("superseded", "accepted", LCD_KEY),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        o["o1"]["observation_id"],
        o["o2"]["observation_id"],
        o["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    expected_id = _h16("value_conflict|" + CASE_KEY)
    assert discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY) == expected_id
    assert field(vc, "discrepancy_id") == expected_id
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != YELLOW_KEY for d in discs)


def test_ac_disc2_002_unstable_single_sighting_not_low_support(tmp_path):
    ledger, _ = _build(include_o8=False)
    result = _detect(ledger, tmp_path)
    discs = list(field(result, "discrepancies"))
    low_yellow = [
        d for d in discs
        if field(d, "kind") == "low_support" and field(d, "claim_key") == YELLOW_KEY
    ]
    assert low_yellow == []
    assert all(field(d, "kind") != "low_support" for d in discs)