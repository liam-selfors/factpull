# hotdocs-criterion: sha256:0535fbaef281f728236ca6a9f5566b52cb4c9b08e27e3ce1833fb773d987ee41
import dataclasses
import hashlib
import importlib.util
import json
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    candidates = []
    candidates.append(Path(os.getcwd()) / "gen" / "fact-ledger")
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    try:
        path = _find_fact_ledger_path()
        if path is None:
            return _FallbackLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except OSError:
                pass
        module = load_module(str(path), "fact_ledger")
        return module.Ledger
    except Exception:
        return _FallbackLedger


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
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


def observation_id(run_id, fact):
    payload = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value):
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
        "evidence": evidence(),
    }


def entity_fact(entity_type, name, confidence=0.9):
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
        "evidence": evidence(confidence),
    }


def rel_fact():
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
        "evidence": evidence(),
    }


def run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + run_id,
        "started_at": started_at,
    }


def obs(run_id, fact):
    return {
        "observation_id": observation_id(run_id, fact),
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build(include_o8=True):
    runs = [
        run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]
    o = {}
    o["o0"] = obs("r0", attr_fact("Case thickness", "3 cm"))
    o["o1"] = obs("r1", attr_fact("Case thickness", "2.5 cm"))
    o["o2"] = obs("r2", attr_fact("case thickness", "2.5 cm"))
    o["o3"] = obs("r1", entity_fact("action_item", "Write report"))
    o["o4"] = obs("r1", attr_fact("Case thickness", "2 cm"))
    o["o5"] = obs("r1", rel_fact())
    o["o6"] = obs("r2", rel_fact())
    o["o7"] = obs("r1", entity_fact("risk", "Yellow", 0.6))
    o["o8"] = obs("r2", entity_fact("risk", "Yellow", 0.6))
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"] + (["o8"] if include_o8 else [])
    observations = [o[n] for n in names]
    Ledger = _ledger_class()
    ledger = Ledger(runs=runs, observations=observations, events=[])
    return ledger, o


CT_KEY = "attribute|decision|case thickness|value"
WR_KEY = "entity|action_item|write report"
LCD_KEY = "relationship|decision|remove lcd|supersedes|decision|basic lcd"
YELLOW_KEY = "entity|risk|yellow"


def test_discrepancy_kinds_values_and_checks():
    ledger, o = build()
    det = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")
    discs = list(field(det, "discrepancies"))

    summary = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert summary == [
        ("value_conflict", "open", CT_KEY),
        ("unstable", "open", WR_KEY),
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
    expected_id = discrepancy_detector.discrepancy_id("value_conflict", CT_KEY)
    assert expected_id == hashlib.sha256(("value_conflict|" + CT_KEY).encode("utf-8")).hexdigest()[:16]
    assert field(vc, "discrepancy_id") == expected_id
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != YELLOW_KEY for d in discs)


def test_without_o8_yellow_is_unstable_not_low_support():
    ledger, o = build(include_o8=False)
    det = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")
    discs = list(field(det, "discrepancies"))
    yellow = [d for d in discs if field(d, "claim_key") == YELLOW_KEY]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert [field(d, "kind") for d in yellow] == ["unstable"]