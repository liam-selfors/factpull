# hotdocs-criterion: sha256:9d735795a9a29c65d2a655072daca3ca7ba4cad26670f338772c5aca91200efe
import copy
import dataclasses
import importlib.util
import os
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _gen_dir():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _repo_root_kwargs():
    gen = _gen_dir()
    if gen is None:
        return {}
    return {"repo_root": str(gen.parent)}


def _fact_ledger():
    gen = _gen_dir()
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
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


RUN = {
    "run_id": "rb",
    "kind": "extraction",
    "source_id": "b.eml",
    "content_hash": "hb",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "db",
    "started_at": "2026-12-20T10:00:00Z",
}

CLAIM_KEY = "attribute|contract|alder|value"

OB = {
    "observation_id": "ob",
    "run_id": "rb",
    "claim_key": CLAIM_KEY,
    "claim_id": "claim-alder-value",
    "message_id": "m2",
    "fact": {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": "10,000",
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.eml",
            "location": None,
            "quote": "The Alder contract is 10,000.",
            "confidence": 0.9,
        },
    },
}

CURRENT = {"b.eml": "hb"}


def make_ledger(observations):
    fl = _fact_ledger()
    cls = getattr(fl, "Ledger", None) if fl is not None else None
    if cls is None:
        cls = _FallbackLedger
    return cls(runs=[copy.deepcopy(RUN)], observations=copy.deepcopy(observations), events=[])


def record_c():
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "invoice",
        "verb": "source_wrong",
        "value": "1,000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "The Alder contract is 10,000.",
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def record_d(value="1200", entity_type="Contract"):
    return {
        "correction_id": "x2",
        "at": "2026-12-27T10:00:00Z",
        "action": "corrected",
        "actor": "person:bo",
        "note": "amendment",
        "verb": "source_wrong",
        "value": value,
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder contract is 10,000",
            "stated_value": "10000",
            "entity_name": "ALDER",
            "attribute": "value",
            "entity_type": entity_type,
        },
    }


def statuses_by_id(result):
    rows = list(field(result, "statuses"))
    return [(field(r, "correction_id"), field(r, "status")) for r in rows]


def _as_dict(value, names):
    return {n: field(value, n) for n in names}


def disputes_of(result):
    out = []
    for d in list(field(result, "disputes")):
        entry = _as_dict(d, ["claim_key", "source_id"])
        entry["corrections"] = [
            _as_dict(c, ["correction_id", "actor", "at", "note", "value"])
            for c in list(field(d, "corrections"))
        ]
        out.append(entry)
    return out


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def test_two_spellings_of_one_statement_with_different_values_are_disputed():
    ledger = make_ledger([OB])
    records = [record_c(), record_d()]
    records_before = copy.deepcopy(records)
    obs_before = copy.deepcopy(list(ledger.observations))

    result = correction_ledger.apply(ledger, dict(CURRENT), records, **_repo_root_kwargs())

    observations = list(field(result, "observations"))
    assert observations == [OB]
    assert statuses_by_id(result) == [("x1", "disputed"), ("x2", "disputed")]
    assert disputes_of(result) == [
        {
            "claim_key": CLAIM_KEY,
            "source_id": "b.eml",
            "corrections": [
                {
                    "correction_id": "x1",
                    "actor": "person:ann",
                    "at": "2026-12-26T10:00:00Z",
                    "note": "invoice",
                    "value": "1,000",
                },
                {
                    "correction_id": "x2",
                    "actor": "person:bo",
                    "at": "2026-12-27T10:00:00Z",
                    "note": "amendment",
                    "value": "1200",
                },
            ],
        }
    ]
    assert records == records_before
    assert list(ledger.observations) == obs_before


def test_two_spellings_with_equal_values_apply_once_with_first_value():
    ledger = make_ledger([OB])
    records = [record_c(), record_d(value="1000")]
    obs_before = copy.deepcopy(list(ledger.observations))

    result = correction_ledger.apply(ledger, dict(CURRENT), records, **_repo_root_kwargs())

    observations = list(field(result, "observations"))
    assert len(observations) == 1
    changed = observations[0]
    assert field(changed, "observation_id") == "ob"
    fact = field(changed, "fact")
    assert field(fact, "value") == "1,000"
    corr_id = _get(changed, "correction_id")
    if corr_id is None:
        corr_id = _get(fact, "correction_id")
    assert corr_id == "x1"
    assert statuses_by_id(result) == [("x1", "applied"), ("x2", "applied")]
    assert list(field(result, "disputes")) == []
    assert list(ledger.observations) == obs_before


def test_disputed_without_any_observation_gives_no_dispute_entry():
    ledger = make_ledger([])
    records = [record_c(), record_d(entity_type=None)]

    result = correction_ledger.apply(ledger, dict(CURRENT), records, **_repo_root_kwargs())

    assert statuses_by_id(result) == [("x1", "disputed"), ("x2", "disputed")]
    assert list(field(result, "disputes")) == []