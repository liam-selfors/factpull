# hotdocs-criterion: sha256:714164305fa697fb6930b13e7987383699e5c1409d0fc7ddbb1b63ba7fad6369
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


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

# claim_key of an attribute fact per fact-ledger: attribute|<type>|<normalized name>|<normalized attribute>
CLAIM_KEY = "attribute|project|project alpha|cost"


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_run(source_id, content_hash):
    digest = "digest-" + source_id
    rid = _sha16("|".join([source_id, content_hash, "m", "p", "1", digest]))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": STARTED,
    }


def make_obs(run, value, message_id):
    fact = make_fact(run["source_id"], value)
    oid = _sha16(
        run["run_id"] + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": CLAIM_KEY,
        "fact": fact,
        "message_id": message_id,
    }


def build(with_notes=False):
    r1 = make_run("march.eml", "h1")
    r2 = make_run("january.eml", "h2")
    runs = [r1, r2]
    obs = [make_obs(r1, "2000", "m1"), make_obs(r2, "1000", "j1")]
    current = {"march.eml": "h1", "january.eml": "h2"}
    if with_notes:
        r3 = make_run("notes.txt", "h3")
        runs.append(r3)
        obs.append(make_obs(r3, "1500", None))
        current["notes.txt"] = "h3"
    return Ledger(runs=runs, observations=obs, events=[]), current


SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def run_detect(ledger, current, said):
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def claim_of(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(claims) == 1
    return claims[0]


def by_kind(detection, kind):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "claim_key") == CLAIM_KEY and field(d, "kind") == kind
    ]


def all_kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def test_same_speaker_later_value_is_superseded():
    ledger, current = build()
    det = run_detect(ledger, current, SAID)
    assert field(claim_of(det), "current_value") == "2000"
    assert "value_conflict" not in all_kinds(det)
    sup = by_kind(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_is_value_conflict():
    ledger, current = build()
    det = run_detect(ledger, current, None)
    assert field(claim_of(det), "current_value") == "1000"
    vc = by_kind(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_third_source_conflicts_but_does_not_replace():
    ledger, current = build(with_notes=True)
    det = run_detect(ledger, current, SAID)
    assert field(claim_of(det), "current_value") == "2000"
    vc = by_kind(det, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1500", "2000"]
    assert field(d, "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value. "
        "(notes.txt has no date)"
    )


def test_same_month_is_same_time():
    ledger, current = build()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    det = run_detect(ledger, current, said)
    vc = by_kind(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(claim_of(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    ledger, current = build()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    det = run_detect(ledger, current, said)
    vc = by_kind(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    ledger, current = build()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    det = run_detect(ledger, current, said)
    assert "value_conflict" not in all_kinds(det)
    assert field(claim_of(det), "current_value") == "2000"