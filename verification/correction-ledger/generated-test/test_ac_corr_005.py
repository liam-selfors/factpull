# hotdocs-criterion: sha256:82905d125ae717cd720e7c5f27ffb89655043b1f4d26249e3cfd991d49256b73
"""AC-CORR-005: apply with disputed corrections, a not_a_fact correction and a missing fact."""

import copy
import importlib.util
import os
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
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "fact_ledger")


def _fact(source_id, entity_name, attribute, value, quote):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }


RA = {
    "run_id": "ra",
    "kind": "extract",
    "source_id": "a.eml",
    "content_hash": "ha",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "da",
    "started_at": "2026-12-20T09:00:00Z",
}
RB = {
    "run_id": "rb",
    "kind": "extract",
    "source_id": "b.eml",
    "content_hash": "hb",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "db",
    "started_at": "2026-12-20T09:05:00Z",
}

O0 = {
    "observation_id": "o0",
    "run_id": "ra",
    "claim_key": "attribute|contract|alder|price",
    "fact": _fact("a.eml", "Alder", "price", "700", "Alder price is 700"),
    "message_id": "m0",
    "claim_id": "c1",
}
OA = {
    "observation_id": "oa",
    "run_id": "ra",
    "claim_key": "attribute|contract|alder|value",
    "fact": _fact("a.eml", "Alder", "value", "1,000", "Alder is worth 1,000"),
    "message_id": "m1",
    "claim_id": "c2",
}
OB = {
    "observation_id": "ob",
    "run_id": "rb",
    "claim_key": "attribute|contract|alder|value",
    "fact": _fact("b.eml", "Alder", "value", "900", "Alder costs 900"),
    "message_id": "m2",
    "claim_id": "c2",
}

CURRENT = {"a.eml": "ha", "b.eml": "hb"}

TARGET_C = {
    "kind": "statement",
    "source_id": "b.eml",
    "message_id": "m2",
    "quote": "Alder costs 900",
    "stated_value": "900",
    "entity_name": "Alder",
    "attribute": "value",
    "entity_type": None,
}

# Same target, keys inserted in another order.
TARGET_D = {
    "entity_type": None,
    "attribute": "value",
    "entity_name": "Alder",
    "stated_value": "900",
    "quote": "Alder costs 900",
    "message_id": "m2",
    "source_id": "b.eml",
    "kind": "statement",
}


def _record_c(verb="source_wrong", value="1000"):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": verb,
        "target": dict(TARGET_C),
        "value": value,
    }


def _record_d():
    return {
        "correction_id": "x2",
        "at": "2026-12-26T11:30:00Z",
        "action": "corrected",
        "actor": "person:bo",
        "note": "per quote",
        "verb": "source_wrong",
        "target": dict(TARGET_D),
        "value": "1200",
    }


def _ledger(observations):
    fl = _fact_ledger()
    return fl.Ledger(
        runs=[copy.deepcopy(RA), copy.deepcopy(RB)],
        observations=copy.deepcopy(observations),
        events=[],
    )


def _status_of(statuses, cid):
    rows = [r for r in statuses if field(r, "correction_id") == cid]
    assert len(rows) == 1, (cid, statuses)
    return field(rows[0], "status")


def test_two_corrections_about_one_statement_are_disputed(tmp_path):
    ledger = _ledger([O0, OA, OB])
    before = copy.deepcopy((ledger.runs, ledger.observations, ledger.events))
    c = _record_c()
    d = _record_d()

    applied = correction_ledger.apply(ledger, dict(CURRENT), [c, d], repo_root=str(tmp_path))

    # Neither applies: observations are unchanged (ob included).
    observations = list(field(applied, "observations"))
    assert observations == [O0, OA, OB]
    ob_out = [o for o in observations if field(o, "observation_id") == "ob"]
    assert len(ob_out) == 1 and ob_out[0] == OB

    statuses = list(field(applied, "statuses"))
    assert [field(r, "correction_id") for r in statuses] == ["x1", "x2"]
    assert _status_of(statuses, "x1") == "disputed"
    assert _status_of(statuses, "x2") == "disputed"

    disputes = list(field(applied, "disputes"))
    assert len(disputes) == 1, disputes
    entry = disputes[0]
    assert field(entry, "claim_key") == "attribute|contract|alder|value"
    assert field(entry, "source_id") == "b.eml"
    corrections = list(field(entry, "corrections"))
    expected = [
        {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z",
         "note": "per invoice", "value": "1000"},
        {"correction_id": "x2", "actor": "person:bo", "at": d["at"],
         "note": d["note"], "value": "1200"},
    ]
    assert len(corrections) == 2
    for got, want in zip(corrections, expected):
        for key, val in want.items():
            assert field(got, key) == val, (key, got)

    # The input is not changed.
    assert (ledger.runs, ledger.observations, ledger.events) == before


def test_not_a_fact_leaves_the_match_out(tmp_path):
    ledger = _ledger([OA, OB])
    c = _record_c(verb="not_a_fact", value=None)

    applied = correction_ledger.apply(ledger, dict(CURRENT), [c], repo_root=str(tmp_path))

    assert list(field(applied, "observations")) == [OA]
    assert dict(field(applied, "notes")) == {"attribute|contract|alder|value": "not a fact: x1"}


def test_missing_fact_adds_a_correction_run_and_observation(tmp_path):
    ledger = _ledger([OA, OB])
    m = {
        "correction_id": "x3",
        "at": "2026-12-26T12:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "phase two was left out",
        "verb": "missing",
        "target": {
            "kind": "missing",
            "source_id": "a.eml",
            "message_id": "m1",
            "quote": "and 1,500 for phase two",
            "entity_type": "contract",
            "entity_name": "Alder",
            "attribute": "phase_two_value",
        },
        "value": "1500",
    }

    applied = correction_ledger.apply(ledger, dict(CURRENT), [m], repo_root=str(tmp_path))

    runs = list(field(applied, "runs"))
    assert runs, runs
    last_run = runs[-1]
    expected_run = {
        "run_id": "correction:x3",
        "kind": "correction",
        "source_id": "a.eml",
        "content_hash": "ha",
        "model": "correction",
        "prompt_version": "correction",
        "pass_no": 1,
        "output_digest": "x3",
        "started_at": m["at"],
    }
    for key, val in expected_run.items():
        assert field(last_run, key) == val, (key, last_run)

    observations = list(field(applied, "observations"))
    last_obs = observations[-1]
    assert field(last_obs, "observation_id") == "correction:x3"
    assert field(last_obs, "run_id") == "correction:x3"
    assert field(last_obs, "claim_key") == "attribute|contract|alder|phase_two_value"
    assert field(field(last_obs, "fact"), "value") == "1500"
    assert field(last_obs, "entered_by") == "person:liam"

    statuses = list(field(applied, "statuses"))
    assert _status_of(statuses, "x3") == "applied"