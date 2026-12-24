# hotdocs-criterion: sha256:a98b87ce2d879b97dd1f7295a2e72ab82c222244d695ce0f78016360d22b9e5e
import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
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


@dataclass(eq=True)
class _LocalLedger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _find_fact_ledger_path():
    candidates = []
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in candidates:
        try:
            if not base.is_dir():
                continue
            flat = base / "fact_ledger.py"
            if flat.is_file():
                return flat
            pkg = base / "fact_ledger" / "__init__.py"
            if pkg.is_file():
                return pkg
        except OSError:
            continue
    return None


_FL_CACHE = []


def get_fact_ledger():
    if _FL_CACHE:
        return _FL_CACHE[0]
    module = None
    try:
        path = _find_fact_ledger_path()
        if path is not None:
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        module = existing
                except OSError:
                    module = None
            if module is None:
                module = load_module(str(path), "fact_ledger")
    except Exception:
        module = None
    _FL_CACHE.append(module)
    return module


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


def make_ledger(runs, observations, events):
    fl = get_fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return _LocalLedger(runs=runs, observations=observations, events=events)


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
ETYPE = "decision"

RUN_SPECS = [
    ("r1", "s", "h1"),
    ("r2", "t", "h2"),
    ("r3", "u", "h3"),
    ("r4", "m", "h4"),
    ("r5", "d", "h5"),
]
SOURCE_OF = {rid: src for rid, src, _ in RUN_SPECS}
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def make_runs():
    runs = []
    for rid, src, h in RUN_SPECS:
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


def evidence(run_id, start):
    return {
        "source_id": SOURCE_OF[run_id],
        "location": {"start": start} if start is not None else None,
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(run_id, name, attribute, value, start=None):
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
        "evidence": evidence(run_id, start),
    }


def rel_fact(run_id, name, relation, target_name, start=None):
    return {
        "kind": "relationship",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": ETYPE,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(run_id, start),
    }


def entity_fact(run_id, name, start=None):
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
        "evidence": evidence(run_id, start),
    }


def obs(oid, run_id, fact, key=None):
    return {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def entity_key(name):
    return claim_key({"kind": "entity", "entity_type": ETYPE, "entity_name": name})


def build_ledger(include_o6=True, with_entities=False):
    observations = [
        obs("o1", "r1", attr_fact("r1", "Budget", "amount", "$4MM", 100)),
        obs("o2", "r1", attr_fact("r1", "Budget", "amount", "$5MM", 900)),
        obs("o3", "r2", attr_fact("r2", "Raptor approval", "date", "2000-05")),
        obs("o4", "r3", attr_fact("r3", "Raptor approval", "date", "May 2000")),
    ]
    if with_entities:
        observations.append(obs("o9", "r4", entity_fact("r4", "Advanced chip")))
    observations.append(obs("o5", "r4", attr_fact("r4", "Advanced chip", "chip", "advanced chip", 50), key="K"))
    if include_o6:
        observations.append(obs("o6", "r4", rel_fact("r4", "Regular chip", "supersedes", "Advanced chip", 400)))
    if with_entities:
        observations.append(obs("o8", "r5", entity_fact("r5", "Chip")))
    observations.append(obs("o7", "r5", attr_fact("r5", "Chip", "chip", "regular chip"), key="K"))
    return make_ledger(make_runs(), observations, [])


def claim_by_key(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, (key, matches)
    return matches[0]


def discs_for(detection, key):
    return [d for d in field(detection, "discrepancies") if field(d, "claim_key") == key]


BUDGET_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Budget", "attribute": "amount"})
RAPTOR_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Raptor approval", "attribute": "date"})
REL_KEY = claim_key({
    "kind": "relationship", "entity_type": ETYPE, "entity_name": "Regular chip",
    "relation": "supersedes", "target_type": ETYPE, "target_name": "Advanced chip",
})


def test_full_ledger_retired_entity_and_canonical_values():
    det = discrepancy_detector.detect(build_ledger(), dict(CURRENT), now=NOW)
    discs = field(det, "discrepancies")
    assert not [d for d in discs if field(d, "kind") == "value_conflict"]

    budget = claim_by_key(det, BUDGET_KEY)
    assert field(budget, "current_value") == "$5mm"
    bd = [(field(d, "kind"), field(d, "status")) for d in discs_for(det, BUDGET_KEY)]
    assert ("superseded", "accepted") in bd
    sup = [d for d in discs_for(det, BUDGET_KEY) if field(d, "kind") == "superseded"][0]
    assert list(field(sup, "values")) == ["$4mm", "$5mm"]
    assert field(sup, "suggested_check") == (
        "amount changed to $5mm; earlier $4mm. Confirm the earlier value no longer holds."
    )

    raptor = claim_by_key(det, RAPTOR_KEY)
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == RAPTOR_KEY]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = claim_by_key(det, "K")
    assert field(k, "current_value") == "regular chip"
    ksup = [d for d in discs_for(det, "K") if field(d, "kind") == "superseded"]
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip changed to regular chip; earlier advanced chip. Confirm the earlier value no longer holds."
    )

    claim_by_key(det, REL_KEY)
    rd = [(field(d, "kind"), field(d, "status")) for d in discs_for(det, REL_KEY)]
    assert ("superseded", "accepted") in rd


def test_without_supersedes_is_value_conflict_tie_to_smaller():
    det = discrepancy_detector.detect(build_ledger(include_o6=False), dict(CURRENT), now=NOW)
    k = claim_by_key(det, "K")
    vc = [d for d in discs_for(det, "K") if field(d, "kind") == "value_conflict"]
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(k, "current_value") == "advanced chip"


def test_contradictions_with_retired_subject_are_dropped():
    ledger = build_ledger(include_o6=True, with_entities=True)
    chip_key = entity_key("Chip")
    adv_key = entity_key("Advanced chip")
    det = discrepancy_detector.detect(
        ledger, dict(CURRENT), now=NOW,
        contradictions=[["K", chip_key], [adv_key, chip_key]],
    )
    keys = [field(c, "claim_key") for c in field(det, "claims")]
    assert "K" in keys and chip_key in keys and adv_key in keys
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]