# hotdocs-criterion: sha256:6d89061b3bd532429cca34af0e9b80421ec020a634e64660da03da6ef8d46754
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import discrepancy_detector


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"
ETYPE = "decision"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# Local implementations of fact-ledger's documented key functions.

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


def _ledger_class():
    try:
        gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


SOURCES = [("r1", "s", "h1"), ("r2", "t", "h2"), ("r3", "u", "h3"), ("r4", "m", "h4"), ("r5", "d", "h5")]


def _runs():
    runs = {}
    for name, src, h in SOURCES:
        rid = run_id(src, h, "m", "p", 1, "digest-" + src)
        runs[name] = {
            "run_id": rid,
            "kind": "extract",
            "source_id": src,
            "content_hash": h,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + src,
            "started_at": STARTED,
        }
    return runs


def _evidence(src, start):
    return {
        "source_id": src,
        "location": {"start": start} if start is not None else None,
        "quote": "q",
        "confidence": 0.9,
    }


def _attr(name, attribute, value, src, start=None):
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
        "evidence": _evidence(src, start),
    }


def _rel(name, relation, target, src, start=None):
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
        "evidence": _evidence(src, start),
    }


def _entity(name, src, start=None):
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
        "evidence": _evidence(src, start),
    }


def entity_key(name):
    return claim_key({"kind": "entity", "entity_type": ETYPE, "entity_name": name})


def _obs(run, fact, key=None):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build(with_o6=True, with_entities=False):
    runs = _runs()
    r1, r2, r3, r4, r5 = (runs[k] for k in ("r1", "r2", "r3", "r4", "r5"))
    obs = [
        _obs(r1, _attr("Budget", "amount", "$4MM", "s", 100)),
        _obs(r1, _attr("Budget", "amount", "$5MM", "s", 900)),
        _obs(r2, _attr("Raptor approval", "date", "2000-05", "t")),
        _obs(r3, _attr("Raptor approval", "date", "May 2000", "u")),
    ]
    if with_entities:
        obs.append(_obs(r4, _entity("Advanced chip", "m")))  # o9
    obs.append(_obs(r4, _attr("Advanced chip", "chip", "advanced chip", "m", 50), "K"))  # o5
    if with_o6:
        obs.append(_obs(r4, _rel("Regular chip", "supersedes", "Advanced chip", "m", 400)))  # o6
    if with_entities:
        obs.append(_obs(r5, _entity("Chip", "d")))  # o8
    obs.append(_obs(r5, _attr("Chip", "chip", "regular chip", "d"), "K"))  # o7
    Ledger = _ledger_class()
    return Ledger(runs=[runs[k] for k in ("r1", "r2", "r3", "r4", "r5")], observations=obs, events=[])


CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def _detect(ledger, **kw):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, **kw)


def _claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, key
    return found[0]


def _discs(detection, key, kind=None):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and (kind is None or field(d, "kind") == kind)
    ]


BUDGET_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Budget", "attribute": "amount"})
RAPTOR_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Raptor approval", "attribute": "date"})
REL_KEY = claim_key({
    "kind": "relationship", "entity_type": ETYPE, "entity_name": "Regular chip",
    "relation": "supersedes", "target_type": ETYPE, "target_name": "Advanced chip",
})


def test_retired_entities_and_canonical_values():
    det = _detect(build())
    discs = field(det, "discrepancies")
    assert not [d for d in discs if field(d, "kind") == "value_conflict"]

    budget = _claim(det, BUDGET_KEY)
    assert field(budget, "current_value") == "$5mm"
    sup = _discs(det, BUDGET_KEY, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount changed to $5mm; earlier $4mm. Confirm the earlier value no longer holds."
    )

    raptor = _claim(det, RAPTOR_KEY)
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == RAPTOR_KEY]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = _claim(det, "K")
    assert field(k, "current_value") == "regular chip"
    ksup = _discs(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip changed to regular chip; earlier advanced chip. Confirm the earlier value no longer holds."
    )

    rsup = _discs(det, REL_KEY, "superseded")
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_without_supersedes_values_conflict():
    det = _detect(build(with_o6=False))
    vc = _discs(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(_claim(det, "K"), "current_value") == "advanced chip"


def test_contradictions_with_retired_side_dropped():
    ledger = build(with_entities=True)
    chip = entity_key("Chip")
    adv = entity_key("Advanced chip")
    det = _detect(ledger, contradictions=[["K", chip], [adv, chip]])
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]