# hotdocs-criterion: sha256:fab0b95d35207c3cce17bc1f6c9017efdf37d91f90e8d115b621dbba1942bc18
import hashlib
import json
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def make_run(source_id, content_hash):
    digest = "digest-" + source_id
    return {
        "run_id": _run_id(source_id, content_hash, "m", "p", 1, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": STARTED,
    }


def make_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Project Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_obs(run, value, message_id):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


R1 = make_run("march.eml", "h1")
R2 = make_run("january.eml", "h2")
R3 = make_run("notes.txt", "h3")
O1 = make_obs(R1, "2000", "m1")
O2 = make_obs(R2, "1000", "j1")
O3 = make_obs(R3, "1500", None)
KEY = O1["claim_key"]

SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time"]},
}

CURRENT2 = {"march.eml": "h1", "january.eml": "h2"}
CURRENT3 = {"march.eml": "h1", "january.eml": "h2", "notes.txt": "h3"}


def first_ledger():
    return Ledger([dict(R1), dict(R2)], [dict(O1), dict(O2)], [])


def third_ledger():
    return Ledger([dict(R1), dict(R2), dict(R3)], [dict(O1), dict(O2), dict(O3)], [])


def run_detect(ledger, current, said):
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def the_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == KEY]
    assert len(claims) == 1
    return claims[0]


def discs(detection, kind=None):
    return [d for d in field(detection, "discrepancies")
            if field(d, "claim_key") == KEY and (kind is None or field(d, "kind") == kind)]


def all_kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def test_dated_newer_statement_supersedes():
    det = run_detect(first_ledger(), CURRENT2, SAID)
    assert field(the_claim(det), "current_value") == "2000"
    assert "value_conflict" not in all_kinds(det)
    sup = discs(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "cost changed to 2000 on 2024-03-04; earlier 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_values_conflict():
    det = run_detect(first_ledger(), CURRENT2, None)
    assert field(the_claim(det), "current_value") == "1000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_statement_never_replaces_dated():
    det = run_detect(third_ledger(), CURRENT3, SAID)
    assert field(the_claim(det), "current_value") == "2000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1500", "2000"]
    assert field(d, "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value. "
        "(notes.txt has no date)"
    )


def test_same_month_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month"]},
    }
    det = run_detect(first_ledger(), CURRENT2, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(the_claim(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time"]},
    }
    det = run_detect(first_ledger(), CURRENT2, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time"]},
    }
    det = run_detect(first_ledger(), CURRENT2, said)
    assert "value_conflict" not in all_kinds(det)
    assert field(the_claim(det), "current_value") == "2000"