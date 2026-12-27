# hotdocs-criterion: sha256:da705feec54e5c02b621e3c5fa25901a147c7482baf9ccab5c58b94f4f9c65a5
import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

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
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    candidates = []
    try:
        for p in Path(correction_ledger.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p)
                break
    except Exception:
        pass
    candidates.append(Path(os.getcwd()) / "gen")
    for gen in candidates:
        base = gen / "fact-ledger"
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
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _LocalLedger)
        module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    )


CURRENT = {"b.docx": "hb"}
QUOTE1 = "The Alder contract is 10,000."


def _run(run_id, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.docx",
        "content_hash": "hb",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + str(pass_no),
        "started_at": "2026-12-20T10:00:00Z",
    }


def _obs(observation_id, run_id, message_id, entity_type, quote, value="10,000"):
    fact = {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": "Alder",
        "attribute": "value",
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.docx",
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }
    key = _claim_key(fact)
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": key,
        "claim_id": key,
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(with_o4=False):
    runs = [_run("r1", 1), _run("r2", 2)]
    observations = [
        _obs("o1", "r1", "b.docx#4", "contract", "The Alder contract is 10,000."),
        _obs("o2", "r2", "b.docx#4", "project", "Alder contract is 10,000"),
        _obs("o3", "r1", "b.docx#9", "contract", "Still 10,000 as far as I know."),
    ]
    if with_o4:
        observations.append(
            _obs("o4", "r1", "b.docx#3", "contract", "Alder is 12,000.", value="12,000")
        )
    cls = _ledger_class()
    return cls(runs=runs, observations=observations, events=[])


def _record(message_id="b.docx#4", quote=QUOTE1):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1,000",
        "target": {
            "kind": "statement",
            "source_id": "b.docx",
            "message_id": message_id,
            "quote": quote,
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def _by_id(observations):
    out = {}
    for o in observations:
        out[field(o, "observation_id")] = o
    return out


def _get(obs, name):
    if isinstance(obs, dict) and name in obs:
        return obs[name]
    if not isinstance(obs, dict) and hasattr(obs, name):
        return getattr(obs, name)
    fact = field(obs, "fact")
    return field(fact, name)


def _assert_corrected(obs):
    assert field(field(obs, "fact"), "value") == "1,000"
    assert _get(obs, "stated_value") == "10,000"
    assert _get(obs, "correction_id") == "x1"


def _run_apply(ledger, record, tmp_path):
    ledger_before = copy.deepcopy((ledger.runs, ledger.observations, ledger.events))
    record_before = copy.deepcopy(record)
    applied = correction_ledger.apply(ledger, dict(CURRENT), [record])
    assert (ledger.runs, ledger.observations, ledger.events) == ledger_before
    assert record == record_before
    return applied, ledger_before[1]


def _single_status(applied):
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    row = statuses[0]
    assert field(row, "correction_id") == "x1"
    return row


def test_exact_statement_applied_to_every_pass_reading(tmp_path):
    ledger = _ledger()
    applied, original = _run_apply(ledger, _record(), tmp_path)
    out = _by_id(field(applied, "observations"))
    orig = _by_id(original)
    _assert_corrected(out["o1"])
    _assert_corrected(out["o2"])
    assert out["o3"] == orig["o3"]
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") is None


def test_quote_changed_still_applies(tmp_path):
    ledger = _ledger()
    applied, original = _run_apply(
        ledger, _record(quote="The contract with Alder is 10,000."), tmp_path
    )
    out = _by_id(field(applied, "observations"))
    orig = _by_id(original)
    _assert_corrected(out["o1"])
    _assert_corrected(out["o2"])
    assert out["o3"] == orig["o3"]
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") == "quote_changed"


def test_message_changed_applies_to_same_quote_only(tmp_path):
    ledger = _ledger()
    applied, original = _run_apply(ledger, _record(message_id="b.docx#3"), tmp_path)
    out = _by_id(field(applied, "observations"))
    orig = _by_id(original)
    _assert_corrected(out["o1"])
    assert out["o2"] == orig["o2"]
    assert out["o3"] == orig["o3"]
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") == "message_changed"


def test_source_now_states_other_value_not_applied(tmp_path):
    ledger = _ledger(with_o4=True)
    applied, original = _run_apply(ledger, _record(message_id="b.docx#3"), tmp_path)
    observations = list(field(applied, "observations"))
    assert observations == list(original)
    row = _single_status(applied)
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"