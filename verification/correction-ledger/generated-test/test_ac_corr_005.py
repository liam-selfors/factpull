# hotdocs-criterion: sha256:b26a5ba5aeef03f591620a857dbaf4fb55406ad4e0353a6970c828acf9b34157
import copy
import dataclasses
import os
from pathlib import Path

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return os.getcwd()
    for p in here.parents:
        if p.name == "gen":
            return str(p.parent)
    return os.getcwd()


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def _evidence(source_id, quote):
    return {
        "source_id": source_id,
        "location": {"row": None, "column": None, "pointer": None, "start": 0, "end": len(quote), "page": None},
        "quote": quote,
        "confidence": 0.9,
    }


def _fact(source_id, quote, entity_name, attribute, value):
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
        "evidence": _evidence(source_id, quote),
    }


RA = {
    "run_id": "ra", "kind": "extract", "source_id": "a.eml", "content_hash": "ha",
    "model": "model-1", "prompt_version": "p1", "pass_no": 1, "output_digest": "da",
    "started_at": "2026-12-20T09:00:00Z",
}
RB = {
    "run_id": "rb", "kind": "extract", "source_id": "b.eml", "content_hash": "hb",
    "model": "model-1", "prompt_version": "p1", "pass_no": 1, "output_digest": "db",
    "started_at": "2026-12-20T09:05:00Z",
}
CURRENT = {"a.eml": "ha", "b.eml": "hb"}

QUOTE_A = "Alder is 1,000 for phase one"
QUOTE_B = "Alder costs 900"

OA = {
    "observation_id": "oa", "run_id": "ra",
    "claim_key": "attribute|contract|alder|phase_one_value",
    "fact": _fact("a.eml", QUOTE_A, "Alder", "phase_one_value", "1,000"),
    "message_id": "m1", "claim_id": "ca",
}
OB = {
    "observation_id": "ob", "run_id": "rb",
    "claim_key": "attribute|contract|alder|value",
    "fact": _fact("b.eml", QUOTE_B, "Alder", "value", "900"),
    "message_id": "m2", "claim_id": "cb",
}
O0 = {
    "observation_id": "o0", "run_id": "ra",
    "claim_key": "attribute|contract|alder|price",
    "fact": _fact("a.eml", "Alder price was 800", "Alder", "price", "800"),
    "message_id": "m0", "claim_id": "c1",
}


def _ledger(observations):
    return Ledger(runs=[copy.deepcopy(RA), copy.deepcopy(RB)],
                  observations=copy.deepcopy(observations), events=[])


def _target_c():
    return {
        "kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote": QUOTE_B,
        "stated_value": "900", "entity_name": "Alder", "attribute": "value", "entity_type": None,
    }


def _target_d():
    # same target, keys in another order
    return {
        "entity_type": None, "attribute": "value", "entity_name": "Alder", "stated_value": "900",
        "quote": QUOTE_B, "message_id": "m2", "source_id": "b.eml", "kind": "statement",
    }


def _record_c(verb="source_wrong", value="1000"):
    return {
        "correction_id": "x1", "at": "2026-12-26T10:00:00Z", "action": "corrected",
        "actor": "person:liam", "note": "per invoice", "verb": verb,
        "target": _target_c(), "value": value,
    }


D_AT = "2026-12-26T11:00:00Z"
D_NOTE = "per signed contract"


def _record_d():
    return {
        "correction_id": "x2", "at": D_AT, "action": "corrected",
        "actor": "person:bo", "note": D_NOTE, "verb": "source_wrong",
        "target": _target_d(), "value": "1200",
    }


M_AT = "2026-12-26T12:00:00Z"


def _record_m():
    return {
        "correction_id": "x3", "at": M_AT, "action": "corrected",
        "actor": "person:liam", "note": "they left it out", "verb": "missing",
        "target": {
            "kind": "missing", "source_id": "a.eml", "message_id": "m1",
            "quote": "and 1,500 for phase two", "entity_type": "contract",
            "entity_name": "Alder", "attribute": "phase_two_value",
        },
        "value": "1500",
    }


def _status(applied, cid):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == cid]
    assert len(rows) == 1, rows
    return field(rows[0], "status")


def test_disputed_corrections_give_one_dispute_group():
    ledger = _ledger([O0, OA, OB])
    records = [_record_c(), _record_d()]
    ledger_before = copy.deepcopy(ledger)
    records_before = copy.deepcopy(records)

    applied = correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=_repo_root())

    observations = list(field(applied, "observations"))
    assert observations == [O0, OA, OB]
    assert _status(applied, "x1") == "disputed"
    assert _status(applied, "x2") == "disputed"

    disputes = list(field(applied, "disputes"))
    assert len(disputes) == 1
    entry = disputes[0]
    assert field(entry, "claim_key") == "attribute|contract|alder|value"
    assert field(entry, "source_id") == "b.eml"
    keys = ("correction_id", "actor", "at", "note", "value")
    corrections = [{k: field(c, k) for k in keys} for c in field(entry, "corrections")]
    assert corrections == [
        {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z",
         "note": "per invoice", "value": "1000"},
        {"correction_id": "x2", "actor": "person:bo", "at": D_AT, "note": D_NOTE, "value": "1200"},
    ]

    assert ledger == ledger_before
    assert records == records_before


def test_not_a_fact_leaves_match_out():
    ledger = _ledger([OA, OB])
    applied = correction_ledger.apply(
        ledger, dict(CURRENT), [_record_c(verb="not_a_fact", value=None)], repo_root=_repo_root()
    )
    assert list(field(applied, "observations")) == [OA]
    notes = field(applied, "notes")
    assert notes["attribute|contract|alder|value"] == "not a fact: x1"


def test_missing_correction_adds_run_and_observation():
    ledger = _ledger([OA, OB])
    applied = correction_ledger.apply(ledger, dict(CURRENT), [_record_m()], repo_root=_repo_root())

    runs = list(field(applied, "runs"))
    last_run = runs[-1]
    expected_run = {
        "run_id": "correction:x3", "kind": "correction", "source_id": "a.eml",
        "content_hash": "ha", "model": None, "prompt_version": None, "pass_no": 1,
        "output_digest": None, "started_at": M_AT,
    }
    for k, v in expected_run.items():
        assert field(last_run, k) == v, k

    observations = list(field(applied, "observations"))
    last_obs = observations[-1]
    assert field(last_obs, "observation_id") == "correction:x3"
    assert field(last_obs, "claim_key") == "attribute|contract|alder|phase_two_value"
    assert field(field(last_obs, "fact"), "value") == "1500"
    assert field(last_obs, "entered_by") == "person:liam"

    assert _status(applied, "x3") == "applied"