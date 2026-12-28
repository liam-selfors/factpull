# hotdocs-criterion: sha256:cf6879af9ccfbd454b8d5c6a35694021d25591e774d636e120c3c6350b82e39d
import copy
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


def _fact_ledger():
    gen = next(p for p in Path(correction_ledger.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


QUOTE = "The Alder contract is 10,000."

RUN = {
    "run_id": "r1",
    "kind": "extract",
    "source_id": "b.eml",
    "content_hash": "h1",
    "model": "m",
    "prompt_version": "p1",
    "pass_no": 1,
    "output_digest": "d1",
    "started_at": "2026-12-01T00:00:00Z",
}

CURRENT = {"b.eml": "h1"}


def _fact(name, attribute, value, quote, start):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.eml",
            "location": {"row": None, "column": None, "pointer": None,
                         "start": start, "end": start + len(quote), "page": None},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _build(ob_value):
    fl = _fact_ledger()
    other_fact = _fact("Birch", "value", "500", "The Birch contract is 500.", 0)
    ob_fact = _fact("Alder", "value", ob_value, QUOTE, 40)
    other = {
        "observation_id": "o0",
        "run_id": "r1",
        "claim_key": fl.claim_key(other_fact),
        "fact": other_fact,
        "message_id": "m1",
    }
    ob = {
        "observation_id": "o1",
        "run_id": "r1",
        "claim_key": fl.claim_key(ob_fact),
        "fact": ob_fact,
        "message_id": "m2",
    }
    ledger = fl.Ledger(runs=[dict(RUN)], observations=[other, ob], events=[])
    return ledger, ob


def _target(stated_value="10,000"):
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": QUOTE,
        "stated_value": stated_value,
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }


def _record(target, value="1000", actor="person:liam", cid="x1"):
    return {
        "correction_id": cid,
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": actor,
        "note": "per invoice",
        "verb": "source_wrong",
        "target": target,
        "value": value,
    }


def _status(applied, cid):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == cid]
    assert len(rows) == 1, field(applied, "statuses")
    return rows[0]


def _obs_with_id(applied, observation_id):
    return [o for o in field(applied, "observations") if field(o, "observation_id") == observation_id]


def test_source_wrong_applied_copy_has_new_value_and_stated_value():
    ledger, ob = _build("10,000")
    before = copy.deepcopy(ledger.observations)
    c = _record(_target())
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c])

    row = _status(applied, "x1")
    assert field(row, "status") == "applied"

    copies = [o for o in field(applied, "observations")
              if isinstance(o, dict) and o.get("correction_id") == "x1"]
    assert len(copies) == 1, field(applied, "observations")
    cp = copies[0]
    fact = cp["fact"]
    assert fact["value"] == "1000"
    stated = cp.get("stated_value", fact.get("stated_value"))
    assert stated == "10,000"
    assert cp["run_id"] == ob["run_id"]
    assert cp["claim_key"] == ob["claim_key"]
    assert cp["message_id"] == "m2"
    assert fact["entity_name"] == "Alder"
    assert fact["attribute"] == "value"
    assert fact["evidence"]["quote"] == QUOTE
    # The original unchanged observation is not kept beside the copy.
    assert not [o for o in field(applied, "observations")
                if isinstance(o, dict) and o.get("fact", {}).get("value") == "10,000"
                and o.get("fact", {}).get("entity_name") == "Alder"]
    # The input is not changed.
    assert ledger.observations == before


def test_stated_value_compared_as_values():
    ledger, _ob = _build("10,000")
    c = _record(_target(stated_value="10000"))
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c])
    assert field(_status(applied, "x1"), "status") == "applied"


def test_source_now_agrees_when_file_fixed_with_separator():
    ledger, ob = _build("1,000")
    original = copy.deepcopy(ob)
    c = _record(_target())
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c])
    row = _status(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_agrees"
    found = _obs_with_id(applied, "o1")
    assert found == [original]
    assert not [o for o in field(applied, "observations")
                if isinstance(o, dict) and o.get("correction_id") == "x1"]


def test_source_now_states_other_value():
    ledger, _ob = _build("12,000")
    c = _record(_target())
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c])
    row = _status(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"


def test_equal_values_by_two_people_are_not_disputed():
    ledger, _ob = _build("10,000")
    c = _record(_target())
    d = _record(_target(), value="1,000", actor="person:mia", cid="x2")
    applied = correction_ledger.apply(ledger, dict(CURRENT), [c, d])
    row_c = _status(applied, "x1")
    row_d = _status(applied, "x2")
    assert field(row_c, "status") != "disputed"
    assert field(row_d, "status") != "disputed"
    assert list(field(applied, "disputes")) == []