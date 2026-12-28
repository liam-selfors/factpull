# hotdocs-criterion: sha256:7733f20e7dee22d33fbfaf2f44f1bc838fe5b50360959005012637834e8d29de
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import correction_ledger


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _find_gen():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _ledger_class():
    gen = _find_gen()
    if gen is None:
        return _FallbackLedger
    slug = "fact-ledger"
    module_name = "fact_ledger"
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        return _FallbackLedger
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _FallbackLedger)
        except OSError:
            pass
    try:
        module = load_module(str(path), module_name)
        return getattr(module, "Ledger", _FallbackLedger)
    except Exception:
        return _FallbackLedger


RUN_A = {
    "run_id": "ra",
    "kind": "extraction",
    "source_id": "a.eml",
    "content_hash": "ha",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "d",
    "started_at": "2026-12-20T10:00:00Z",
}

CURRENT = {"a.eml": "ha"}

RECORD_M = {
    "correction_id": "x3",
    "action": "corrected",
    "verb": "missing",
    "value": "1500",
    "actor": "person:liam",
    "at": "2026-12-26T10:00:00Z",
    "note": "n",
    "target": {
        "kind": "missing",
        "source_id": "a.eml",
        "message_id": "m1",
        "quote": "and 1,500 for  phase two",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "phase_two_value",
    },
}


def _ledger():
    cls = _ledger_class()
    return cls(runs=[copy.deepcopy(RUN_A)], observations=[], events=[])


def _apply(texts=None):
    ledger = _ledger()
    records = [copy.deepcopy(RECORD_M)]
    if texts is None:
        return correction_ledger.apply(ledger, dict(CURRENT), records)
    return correction_ledger.apply(ledger, dict(CURRENT), records, texts=texts)


def _status_of_m(result):
    rows = [r for r in field(result, "statuses") if field(r, "correction_id") == "x3"]
    assert len(rows) == 1, rows
    return rows[0]


def test_applied_without_texts():
    result = _apply()
    row = _status_of_m(result)
    assert field(row, "status") == "applied"
    observations = list(field(result, "observations"))
    assert observations, "expected an added observation"
    assert field(observations[-1], "observation_id") == "correction:x3"


def test_applied_when_quote_present_ignoring_case_and_spacing():
    result = _apply({("a.eml", "m1"): "Alder costs 1,000, AND 1,500 for phase\ntwo."})
    row = _status_of_m(result)
    assert field(row, "status") == "applied"


def test_not_applied_statement_gone_when_quote_absent():
    result = _apply({("a.eml", "m1"): "Alder costs 1,000."})
    row = _status_of_m(result)
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "statement_gone"
    run_ids = [field(r, "run_id") for r in field(result, "runs")]
    assert "correction:x3" not in run_ids
    obs_ids = [field(o, "observation_id") for o in field(result, "observations")]
    assert "correction:x3" not in obs_ids


def test_applied_using_source_text_when_message_has_none():
    result = _apply({("a.eml", None): "Alder costs 1,000, and 1,500 for phase two."})
    row = _status_of_m(result)
    assert field(row, "status") == "applied"


def test_applied_when_source_has_no_text_entry():
    result = _apply({("b.eml", None): "other"})
    row = _status_of_m(result)
    assert field(row, "status") == "applied"