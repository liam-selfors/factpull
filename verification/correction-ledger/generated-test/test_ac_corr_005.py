# hotdocs-criterion: sha256:e6e536a2e34f334a1d28252227adefd40c81ac71abfe04d05adfc1a40db7621c
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import correction_ledger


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
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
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
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing
            except Exception:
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


CURRENT = {"a.eml": "ha", "b.eml": "hb"}

RA = {
    "run_id": "ra", "kind": "extract", "source_id": "a.eml", "content_hash": "ha",
    "model": "m", "prompt_version": "p1", "pass_no": 1, "output_digest": "da",
    "started_at": "2026-12-01T00:00:00Z",
}
RB = {
    "run_id": "rb", "kind": "extract", "source_id": "b.eml", "content_hash": "hb",
    "model": "m", "prompt_version": "p1", "pass_no": 1, "output_digest": "db",
    "started_at": "2026-12-01T00:00:00Z",
}


def _fact(source_id, name, attribute, value, quote, start):
    return {
        "kind": "attribute", "entity_type": "contract", "entity_name": name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"row": None, "column": None, "pointer": None,
                         "start": start, "end": start + len(quote), "page": None},
            "quote": quote, "confidence": 0.9,
        },
    }


O0 = {
    "observation_id": "o0", "run_id": "ra",
    "claim_key": "attribute|contract|alder|price",
    "fact": _fact("a.eml", "Alder", "price", "500", "Alder costs 500", 0),
    "message_id": "m0", "claim_id": "c1",
}
OA = {
    "observation_id": "oa", "run_id": "ra",
    "claim_key": "attribute|contract|alder|phase_one_value",
    "fact": _fact("a.eml", "Alder", "phase_one_value", "800", "Alder is 800 for phase one", 0),
    "message_id": "m1", "claim_id": "c2",
}
OB = {
    "observation_id": "ob", "run_id": "rb",
    "claim_key": "attribute|contract|alder|value",
    "fact": _fact("b.eml", "Alder", "value", "1,200", "Alder is worth 1,200", 0),
    "message_id": "m2", "claim_id": "c3",
}

C_TARGET = {
    "kind": "statement", "source_id": "b.eml", "message_id": "m2",
    "quote": "Alder is worth 1,200", "stated_value": "1,200",
    "entity_name": "Alder", "attribute": "value", "entity_type": None,
}


def _record_c(verb="source_wrong", value="1000"):
    return {
        "correction_id": "x1", "at": "2026-12-26T10:00:00Z", "action": "corrected",
        "actor": "person:liam", "note": "per invoice", "verb": verb,
        "target": dict(C_TARGET), "value": value,
    }


def _record_d():
    target = {}
    for key in reversed(list(C_TARGET.keys())):
        target[key] = C_TARGET[key]
    return {
        "correction_id": "x2", "at": "2026-12-26T11:00:00Z", "action": "corrected",
        "actor": "person:bo", "note": "per contract", "verb": "source_wrong",
        "target": target, "value": "1200",
    }


def _ledger(observations):
    runs = [dict(RA), dict(RB)]
    obs = [copy.deepcopy(o) for o in observations]
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        return fl.Ledger(runs=runs, observations=obs, events=[])
    return _LocalLedger(runs=runs, observations=obs, events=[])


def _status(applied, cid):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == cid]
    assert len(rows) == 1, rows
    return rows[0]


def test_disputed_corrections_neither_applies():
    ledger = _ledger([O0, OA, OB])
    c = _record_c()
    d = _record_d()
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c, d], repo_root=_repo_root())

    observations = list(field(applied, "observations"))
    obs_b = [o for o in observations if field(o, "observation_id") == "ob"]
    assert len(obs_b) == 1
    assert dict(obs_b[0]) == OB

    assert field(_status(applied, "x1"), "status") == "disputed"
    assert field(_status(applied, "x2"), "status") == "disputed"

    disputes = list(field(applied, "disputes"))
    assert len(disputes) == 1
    entry = disputes[0]
    assert field(entry, "claim_key") == "attribute|contract|alder|value"
    assert field(entry, "source_id") == "b.eml"
    corrections = [
        {k: field(x, k) for k in ("correction_id", "actor", "at", "note", "value")}
        for x in field(entry, "corrections")
    ]
    assert corrections == [
        {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z",
         "note": "per invoice", "value": "1000"},
        {"correction_id": "x2", "actor": "person:bo", "at": d["at"],
         "note": d["note"], "value": "1200"},
    ]


def test_not_a_fact_leaves_match_out():
    ledger = _ledger([OA, OB])
    c = _record_c(verb="not_a_fact", value=None)
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c], repo_root=_repo_root())

    observations = [dict(o) for o in field(applied, "observations")]
    assert observations == [OA]
    assert dict(field(applied, "notes")) == {"attribute|contract|alder|value": "not a fact: x1"}


def test_missing_correction_adds_run_and_observation():
    ledger = _ledger([OA, OB])
    m = {
        "correction_id": "x3", "at": "2026-12-26T12:00:00Z", "action": "corrected",
        "actor": "person:liam", "note": "missed it", "verb": "missing",
        "target": {"kind": "missing", "source_id": "a.eml", "message_id": "m1",
                   "quote": "and 1,500 for phase two", "entity_type": "contract",
                   "entity_name": "Alder", "attribute": "phase_two_value"},
        "value": "1500",
    }
    applied = correction_ledger.apply(ledger, dict(CURRENT), [m], repo_root=_repo_root())

    runs = list(field(applied, "runs"))
    assert runs
    run = runs[-1]
    expected_run = {
        "run_id": "correction:x3", "kind": "correction", "source_id": "a.eml",
        "content_hash": "ha", "model": "correction", "prompt_version": "correction",
        "pass_no": 1, "output_digest": "x3", "started_at": m["at"],
    }
    for key, value in expected_run.items():
        assert field(run, key) == value, key

    observations = list(field(applied, "observations"))
    assert observations
    last = observations[-1]
    assert field(last, "observation_id") == "correction:x3"
    assert field(last, "claim_key") == "attribute|contract|alder|phase_two_value"
    assert field(field(last, "fact"), "value") == "1500"
    assert field(last, "entered_by") == "person:liam"

    assert field(_status(applied, "x3"), "status") == "applied"