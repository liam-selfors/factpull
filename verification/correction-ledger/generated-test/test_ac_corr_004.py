# hotdocs-criterion: sha256:3b9ca6da2d4d6eb7223da4b5f7ac6956c20d794473393608ad6f9deb7323408c
import copy
import dataclasses
import hashlib
import importlib.util
import json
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


def _gen_dir():
    for p in Path(correction_ledger.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _repo_root():
    gen = _gen_dir()
    return str(gen.parent) if gen is not None else "."


def _fact_ledger():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


@dataclasses.dataclass(eq=True)
class _StandInLedger:
    runs: list
    observations: list
    events: list


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


QUOTE = "The Alder contract is 10,000."
RUN = {
    "run_id": "run-b-1",
    "kind": "extract",
    "source_id": "b.eml",
    "content_hash": "hash-b-1",
    "model": "model-a",
    "prompt_version": "p1",
    "pass_no": 1,
    "output_digest": "digest-1",
    "started_at": "2026-12-20T10:00:00Z",
}
CURRENT = {"b.eml": "hash-b-1"}


def _ob(value):
    fact = {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.eml",
            "location": {"row": None, "column": None, "pointer": None, "start": 0, "end": len(QUOTE), "page": None},
            "quote": QUOTE,
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": _observation_id(RUN["run_id"], fact),
        "run_id": RUN["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": "m2",
    }


def _ledger(ob):
    fl = None
    try:
        fl = _fact_ledger()
    except Exception:
        fl = None
    if fl is not None and hasattr(fl, "Ledger"):
        return fl.Ledger(runs=[dict(RUN)], observations=[ob], events=[])
    return _StandInLedger(runs=[dict(RUN)], observations=[ob], events=[])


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


def _record(correction_id="x1", actor="person:liam", value="1000", stated_value="10,000", at="2026-12-26T10:00:00Z"):
    return {
        "correction_id": correction_id,
        "at": at,
        "action": "corrected",
        "actor": actor,
        "note": "per invoice",
        "verb": "source_wrong",
        "target": _target(stated_value),
        "value": value,
    }


def _status(applied, correction_id):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == correction_id]
    assert len(rows) == 1, field(applied, "statuses")
    return rows[0]


def _apply(ob, records):
    ledger = _ledger(ob)
    return correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=_repo_root())


def _get(value, name):
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def test_source_wrong_applied_copy_holds_new_value_and_stated_value():
    ob = _ob("10,000")
    snapshot = copy.deepcopy(ob)
    applied = _apply(ob, [_record()])
    row = _status(applied, "x1")
    assert field(row, "status") == "applied"
    copies = [
        o for o in field(applied, "observations")
        if field(o, "claim_key") == snapshot["claim_key"] and field(field(o, "fact"), "value") == "1000"
    ]
    assert len(copies) == 1, field(applied, "observations")
    c = copies[0]
    stated = _get(c, "stated_value")
    if stated is None:
        stated = _get(field(c, "fact"), "stated_value")
    assert stated == "10,000"
    assert ob == snapshot


def test_stated_value_compared_as_value():
    applied = _apply(_ob("10,000"), [_record(stated_value="10000")])
    assert field(_status(applied, "x1"), "status") == "applied"


def test_source_now_agrees():
    ob = _ob("1,000")
    snapshot = copy.deepcopy(ob)
    applied = _apply(ob, [_record()])
    row = _status(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_agrees"
    obs = list(field(applied, "observations"))
    assert snapshot in obs
    assert len(obs) == 1


def test_source_now_states_other_value():
    applied = _apply(_ob("12,000"), [_record()])
    row = _status(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"


def test_equal_values_by_two_people_not_disputed():
    c = _record()
    d = _record(correction_id="x2", actor="person:mia", value="1,000", at="2026-12-26T11:00:00Z")
    applied = _apply(_ob("10,000"), [c, d])
    assert field(_status(applied, "x1"), "status") != "disputed"
    assert field(_status(applied, "x2"), "status") != "disputed"