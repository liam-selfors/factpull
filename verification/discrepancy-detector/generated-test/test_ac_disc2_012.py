# hotdocs-criterion: sha256:949fcfbf131f66f810e0d4edf2ec1fa1fb151ca936935b73c753e5236515b98e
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


def _gen_dir():
    for p in Path(discrepancy_detector.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _repo_root():
    gen = _gen_dir()
    if gen is not None:
        return str(gen.parent)
    return "."


def _fact_ledger():
    candidates = []
    gen = _gen_dir()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    candidates.append(Path(".").resolve() / "gen" / "fact-ledger")
    for base in candidates:
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing
            except OSError:
                pass
        try:
            return load_module(str(path), "fact_ledger")
        except Exception:
            continue
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
ETYPE = "decision"

RUNS = [
    ("r1", "s", "h1"),
    ("r2", "t", "h2"),
    ("r3", "u", "h3"),
    ("r4", "m", "h4"),
    ("r5", "d", "h5"),
]
SOURCE_OF = {rid: sid for rid, sid, _ in RUNS}
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def make_runs():
    return [
        {
            "run_id": rid,
            "kind": "extract",
            "source_id": sid,
            "content_hash": h,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "dig-" + rid,
            "started_at": STARTED,
        }
        for rid, sid, h in RUNS
    ]


def evidence(run, start):
    return {
        "source_id": SOURCE_OF[run],
        "location": None if start is None else {"start": start},
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(run, name, attribute, value, start=None):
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
        "evidence": evidence(run, start),
    }


def rel_fact(run, name, relation, target, start=None):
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
        "evidence": evidence(run, start),
    }


def ent_fact(run, name, start=None):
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
        "evidence": evidence(run, start),
    }


def obs(oid, run, fact, key=None):
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def entity_key(name):
    return claim_key({"kind": "entity", "entity_type": ETYPE, "entity_name": name})


def make_observations(with_o6=True, with_entities=False):
    out = [
        obs("o1", "r1", attr_fact("r1", "Budget", "amount", "$4MM", 100)),
        obs("o2", "r1", attr_fact("r1", "Budget", "amount", "$5MM", 900)),
        obs("o3", "r2", attr_fact("r2", "Raptor approval", "date", "2000-05")),
        obs("o4", "r3", attr_fact("r3", "Raptor approval", "date", "May 2000")),
    ]
    if with_entities:
        out.append(obs("o9", "r4", ent_fact("r4", "Advanced chip")))
    out.append(obs("o5", "r4", attr_fact("r4", "Advanced chip", "chip", "advanced chip", 50), key="K"))
    if with_o6:
        out.append(obs("o6", "r4", rel_fact("r4", "Regular chip", "supersedes", "Advanced chip", 400)))
    if with_entities:
        out.append(obs("o8", "r5", ent_fact("r5", "Chip")))
    out.append(obs("o7", "r5", attr_fact("r5", "Chip", "chip", "regular chip"), key="K"))
    return out


def make_ledger(**kw):
    fl = _fact_ledger()
    cls = getattr(fl, "Ledger", None) if fl is not None else None
    if cls is None:
        cls = _LocalLedger
    return cls(runs=make_runs(), observations=make_observations(**kw), events=[])


BUDGET_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Budget", "attribute": "amount"})
RAPTOR_KEY = claim_key({"kind": "attribute", "entity_type": ETYPE, "entity_name": "Raptor approval", "attribute": "date"})
REL_KEY = claim_key({
    "kind": "relationship", "entity_type": ETYPE, "entity_name": "Regular chip",
    "relation": "supersedes", "target_type": ETYPE, "target_name": "Advanced chip",
})


def claim(det, key):
    found = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, key
    return found[0]


def discs(det, key, kind=None):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == key and (kind is None or field(d, "kind") == kind)
    ]


def test_ac_disc2_012_main():
    det = discrepancy_detector.detect(make_ledger(), dict(CURRENT), now=NOW, repo_root=_repo_root())
    kinds = [field(d, "kind") for d in field(det, "discrepancies")]
    assert "value_conflict" not in kinds

    # Budget
    assert field(claim(det, BUDGET_KEY), "current_value") == "$5mm"
    sup = discs(det, BUDGET_KEY, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds."
    )

    # Raptor approval
    assert field(claim(det, RAPTOR_KEY), "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == RAPTOR_KEY]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    # K
    assert field(claim(det, "K"), "current_value") == "regular chip"
    ksup = discs(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds."
    )

    # Relationship
    claim(det, REL_KEY)
    rsup = discs(det, REL_KEY, "superseded")
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_ac_disc2_012_without_o6():
    det = discrepancy_detector.detect(
        make_ledger(with_o6=False), dict(CURRENT), now=NOW, repo_root=_repo_root()
    )
    vc = discs(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(claim(det, "K"), "current_value") == "advanced chip"


def test_ac_disc2_012_contradictions_with_retired_side():
    ledger = make_ledger(with_entities=True)
    chip = entity_key("Chip")
    adv = entity_key("Advanced chip")
    contradictions = [["K", chip], [adv, chip]]
    det = discrepancy_detector.detect(
        ledger, dict(CURRENT), now=NOW, contradictions=contradictions, repo_root=_repo_root()
    )
    keys = [field(c, "claim_key") for c in field(det, "claims")]
    assert chip in keys and adv in keys and "K" in keys
    kinds = [field(d, "kind") for d in field(det, "discrepancies")]
    assert "contradiction" not in kinds