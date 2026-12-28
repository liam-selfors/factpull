# hotdocs-criterion: sha256:044eebe7674b7d4a515e7ec5195b70fb02328fdd5d90a53e1e46aa7bcbb31fcf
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


def gen_dir():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    candidate = Path(os.getcwd()) / "gen"
    if candidate.is_dir():
        return candidate
    return None


def repo_root():
    gen = gen_dir()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return str(gen.parent)
    return "."


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def ledger_class():
    gen = gen_dir()
    if gen is not None:
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if path.is_file():
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing.Ledger
            try:
                return load_module(str(path), "fact_ledger").Ledger
            except Exception:
                pass
    existing = sys.modules.get("fact_ledger")
    if existing is not None and hasattr(existing, "Ledger"):
        return existing.Ledger
    return _FallbackLedger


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

OB = {
    "observation_id": "ob",
    "run_id": "rb",
    "claim_key": "attribute|contract|alder|value",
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
    cls = ledger_class()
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


def statuses_by_id(applied):
    rows = list(field(applied, "statuses"))
    return [(field(r, "correction_id"), field(r, "status")) for r in rows]


def test_two_spellings_of_one_statement_with_different_values_are_disputed():
    ledger = make_ledger([OB])
    records = [record_c(), record_d()]
    records_before = copy.deepcopy(records)
    applied = correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=repo_root())

    observations = list(field(applied, "observations"))
    assert observations == [OB]
    assert statuses_by_id(applied) == [("x1", "disputed"), ("x2", "disputed")]
    assert list(field(applied, "disputes")) == [
        {
            "claim_key": "attribute|contract|alder|value",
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
    assert list(ledger.observations) == [OB]


def test_two_spellings_agreeing_as_values_apply_first_value_and_id():
    ledger = make_ledger([OB])
    records = [record_c(), record_d(value="1000")]
    applied = correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=repo_root())

    observations = list(field(applied, "observations"))
    assert len(observations) == 1
    obs = observations[0]
    assert field(obs, "observation_id") == "ob"
    fact = field(obs, "fact")
    assert field(fact, "value") == "1,000"
    if isinstance(obs, dict) and "correction_id" in obs:
        correction = obs["correction_id"]
    elif not isinstance(obs, dict) and hasattr(obs, "correction_id"):
        correction = obs.correction_id
    else:
        correction = field(fact, "correction_id")
    assert correction == "x1"
    assert statuses_by_id(applied) == [("x1", "applied"), ("x2", "applied")]
    assert list(field(applied, "disputes")) == []
    assert list(ledger.observations) == [OB]


def test_disputed_without_observations_gives_no_dispute_entry():
    ledger = make_ledger([])
    records = [record_c(), record_d(entity_type=None)]
    applied = correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=repo_root())

    assert statuses_by_id(applied) == [("x1", "disputed"), ("x2", "disputed")]
    assert list(field(applied, "disputes")) == []