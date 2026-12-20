# hotdocs-criterion: sha256:040f3d14fb2580cd726f688b271b72e7c3bdb448d37bb70aab429ddd32e2ee27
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


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


def _detect_kwargs():
    gen = _gen_dir()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return {"repo_root": str(gen.parent)}
    return {}


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return _LocalLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve() and hasattr(existing, "Ledger"):
                return existing.Ledger
        except OSError:
            pass
    try:
        module = load_module(str(path), "fact_ledger")
        return module.Ledger
    except Exception:
        return _LocalLedger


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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
SOURCES = [("r1", "s", "h1"), ("r2", "t", "h2"), ("r3", "u", "h3"), ("r4", "m", "h4"), ("r5", "d", "h5")]
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def _runs():
    runs = {}
    for name, source, content_hash in SOURCES:
        rid = run_id(source, content_hash, "m", "p", 1, "out-" + name)
        runs[name] = {
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "out-" + name,
            "started_at": STARTED,
        }
    return runs


def _evidence(source, start):
    return {
        "source_id": source,
        "location": None if start is None else {"start": start},
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(source, name, attribute, value, start=None):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source, start),
    }


def rel_fact(source, name, relation, target, start=None):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": target,
        "relation": relation,
        "evidence": _evidence(source, start),
    }


def ent_fact(source, name, start=None):
    return {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source, start),
    }


def entity_key(name):
    return claim_key({"kind": "entity", "entity_type": "decision", "entity_name": name})


def build(include_o6=True, with_entities=False):
    runs = _runs()
    spec = []
    spec.append(("r1", attr_fact("s", "Budget", "amount", "$4MM", 100), None))
    spec.append(("r1", attr_fact("s", "Budget", "amount", "$5MM", 900), None))
    spec.append(("r2", attr_fact("t", "Raptor approval", "date", "2000-05"), None))
    spec.append(("r3", attr_fact("u", "Raptor approval", "date", "May 2000"), None))
    if with_entities:
        spec.append(("r4", ent_fact("m", "Advanced chip"), None))  # o9
    spec.append(("r4", attr_fact("m", "Advanced chip", "chip", "advanced chip", 50), "K"))  # o5
    if include_o6:
        spec.append(("r4", rel_fact("m", "Regular chip", "supersedes", "Advanced chip", 400), None))  # o6
    if with_entities:
        spec.append(("r5", ent_fact("d", "Chip"), None))  # o8
    spec.append(("r5", attr_fact("d", "Chip", "chip", "regular chip"), "K"))  # o7
    observations = []
    for run_name, fact, key in spec:
        rid = runs[run_name]["run_id"]
        observations.append({
            "observation_id": observation_id(rid, fact),
            "run_id": rid,
            "claim_key": key if key is not None else claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    run_list = [runs[name] for name, _, _ in SOURCES]
    ledger_cls = _ledger_class()
    return ledger_cls(runs=run_list, observations=observations, events=[])


def claims_by_key(detection):
    return {field(c, "claim_key"): c for c in field(detection, "claims")}


def discs(detection, kind=None, key=None):
    out = []
    for d in field(detection, "discrepancies"):
        if kind is not None and field(d, "kind") != kind:
            continue
        if key is not None and field(d, "claim_key") != key:
            continue
        out.append(d)
    return out


def _budget_key():
    return claim_key(attr_fact("s", "Budget", "amount", "$4MM"))


def _raptor_key():
    return claim_key(attr_fact("t", "Raptor approval", "date", "2000-05"))


def _rel_key():
    return claim_key(rel_fact("m", "Regular chip", "supersedes", "Advanced chip"))


def test_retired_entities_and_standing_values():
    detection = discrepancy_detector.detect(build(), dict(CURRENT), now=NOW, **_detect_kwargs())
    claims = claims_by_key(detection)

    assert discs(detection, kind="value_conflict") == []

    budget = _budget_key()
    assert field(claims[budget], "current_value") == "$5mm"
    sup = discs(detection, kind="superseded", key=budget)
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount changed to $5mm; earlier $4mm. Confirm the earlier value no longer holds."
    )

    raptor = _raptor_key()
    assert field(claims[raptor], "current_value") == "2000-05"
    raptor_values = [v for v in field(detection, "values") if field(v, "claim_key") == raptor]
    assert len(raptor_values) == 1
    assert field(raptor_values[0], "value") == "2000-05"
    assert field(raptor_values[0], "observations") == 2

    assert field(claims["K"], "current_value") == "regular chip"
    sup_k = discs(detection, kind="superseded", key="K")
    assert len(sup_k) == 1
    assert field(sup_k[0], "status") == "accepted"
    assert list(field(sup_k[0], "values")) == ["advanced chip", "regular chip"]
    assert field(sup_k[0], "suggested_check") == (
        "chip changed to regular chip; earlier advanced chip. Confirm the earlier value no longer holds."
    )

    sup_rel = discs(detection, kind="superseded", key=_rel_key())
    assert len(sup_rel) == 1
    assert field(sup_rel[0], "status") == "accepted"


def test_without_supersedes_tie_goes_to_smaller_value():
    detection = discrepancy_detector.detect(
        build(include_o6=False), dict(CURRENT), now=NOW, **_detect_kwargs()
    )
    claims = claims_by_key(detection)
    vc = discs(detection, kind="value_conflict", key="K")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(claims["K"], "current_value") == "advanced chip"


def test_contradictions_with_retired_side_are_dropped():
    ek_chip = entity_key("Chip")
    ek_adv = entity_key("Advanced chip")
    ledger = build(include_o6=True, with_entities=True)
    detection = discrepancy_detector.detect(
        ledger,
        dict(CURRENT),
        now=NOW,
        contradictions=[["K", ek_chip], [ek_adv, ek_chip]],
        **_detect_kwargs()
    )
    claims = claims_by_key(detection)
    assert "K" in claims
    assert ek_chip in claims
    assert ek_adv in claims
    assert discs(detection, kind="contradiction") == []