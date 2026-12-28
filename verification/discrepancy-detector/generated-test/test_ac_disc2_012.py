# hotdocs-criterion: sha256:2517eec766d928a215db8ec5535a956c2de557673899cb605ddca88f0b29366a
import dataclasses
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


def _load_fact_ledger():
    gen = next(
        (p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


_FL = _load_fact_ledger()


def _normalize(text):
    if _FL is not None:
        return _FL.normalize(text)
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    if _FL is not None:
        return _FL.claim_key(fact)
    n = _normalize
    if fact["kind"] == "entity":
        return "|".join(["entity", fact["entity_type"], n(fact["entity_name"])])
    if fact["kind"] == "attribute":
        return "|".join(["attribute", fact["entity_type"], n(fact["entity_name"]), n(fact["attribute"])])
    return "|".join([
        "relationship", fact["entity_type"], n(fact["entity_name"]), n(fact["relation"]),
        fact["target_type"], n(fact["target_name"]),
    ])


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _make_ledger(runs, observations, events):
    if _FL is not None:
        return _FL.Ledger(runs=runs, observations=observations, events=events)
    return _LocalLedger(runs=runs, observations=observations, events=events)


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}
RUN_SOURCES = {"r1": ("s", "h1"), "r2": ("t", "h2"), "r3": ("u", "h3"), "r4": ("m", "h4"), "r5": ("d", "h5")}


def _runs():
    runs = []
    for rid in ["r1", "r2", "r3", "r4", "r5"]:
        src, h = RUN_SOURCES[rid]
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": src,
            "content_hash": h,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + rid,
            "started_at": STARTED,
        })
    return runs


def _evidence(run, start):
    return {
        "source_id": RUN_SOURCES[run][0],
        "location": {"start": start} if start is not None else None,
        "quote": "q",
        "confidence": 0.9,
    }


def _attr(oid, run, entity, attribute, value, start=None, key=None):
    fact = {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": entity,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(run, start),
    }
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": key if key is not None else _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _rel(oid, run, entity, relation, target, start=None):
    fact = {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": entity,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": target,
        "relation": relation,
        "evidence": _evidence(run, start),
    }
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _ent(oid, run, entity, start=None):
    fact = {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": entity,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(run, start),
    }
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _entity_key(name):
    return _claim_key({"kind": "entity", "entity_type": "decision", "entity_name": name})


def _observations(with_o6=True, with_entities=False):
    obs = [
        _attr("o1", "r1", "Budget", "amount", "$4MM", start=100),
        _attr("o2", "r1", "Budget", "amount", "$5MM", start=900),
        _attr("o3", "r2", "Raptor approval", "date", "2000-05"),
        _attr("o4", "r3", "Raptor approval", "date", "May 2000"),
    ]
    if with_entities:
        obs.append(_ent("o9", "r4", "Advanced chip"))
    obs.append(_attr("o5", "r4", "Advanced chip", "chip", "advanced chip", start=50, key="K"))
    if with_o6:
        obs.append(_rel("o6", "r4", "Regular chip", "supersedes", "Advanced chip", start=400))
    if with_entities:
        obs.append(_ent("o8", "r5", "Chip"))
    obs.append(_attr("o7", "r5", "Chip", "chip", "regular chip", key="K"))
    return obs


def _detect(tmp_path, observations, **kwargs):
    ledger = _make_ledger(_runs(), observations, [])
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=str(tmp_path), **kwargs)


def _discs(detection):
    return list(field(detection, "discrepancies"))


def _claim(detection, kind, entity_name=None, claim_key=None):
    for c in field(detection, "claims"):
        if claim_key is not None:
            if field(c, "claim_key") == claim_key:
                return c
        elif field(c, "kind") == kind and field(c, "entity_name") == entity_name:
            return c
    raise AssertionError("claim not found: " + repr((kind, entity_name, claim_key)))


def _disc_for(detection, claim_key, kind):
    found = [d for d in _discs(detection)
             if field(d, "claim_key") == claim_key and field(d, "kind") == kind]
    assert len(found) == 1, repr(_discs(detection))
    return found[0]


def test_ac_disc2_012_retired_entities_and_standing_values(tmp_path):
    det = _detect(tmp_path, _observations())

    assert not [d for d in _discs(det) if field(d, "kind") == "value_conflict"]

    budget = _claim(det, "attribute", "Budget")
    assert field(budget, "current_value") == "$5mm"
    d = _disc_for(det, field(budget, "claim_key"), "superseded")
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["$4mm", "$5mm"]
    assert field(d, "suggested_check") == (
        "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds."
    )

    raptor = _claim(det, "attribute", "Raptor approval")
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == field(raptor, "claim_key")]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = _claim(det, None, claim_key="K")
    assert field(k, "current_value") == "regular chip"
    d = _disc_for(det, "K", "superseded")
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["advanced chip", "regular chip"]
    assert field(d, "suggested_check") == (
        "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds."
    )

    rel = _claim(det, "relationship", "Regular chip")
    d = _disc_for(det, field(rel, "claim_key"), "superseded")
    assert field(d, "status") == "accepted"


def test_ac_disc2_012_without_supersedes_is_value_conflict(tmp_path):
    det = _detect(tmp_path, _observations(with_o6=False))

    d = _disc_for(det, "K", "value_conflict")
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["advanced chip", "regular chip"]
    k = _claim(det, None, claim_key="K")
    assert field(k, "current_value") == "advanced chip"


def test_ac_disc2_012_contradiction_with_retired_side_dropped(tmp_path):
    chip_key = _entity_key("Chip")
    advanced_key = _entity_key("Advanced chip")
    contradictions = [["K", chip_key], [advanced_key, chip_key]]
    det = _detect(tmp_path, _observations(with_entities=True), contradictions=contradictions)

    assert not [d for d in _discs(det) if field(d, "kind") == "contradiction"]