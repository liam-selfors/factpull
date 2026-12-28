# hotdocs-criterion: sha256:93ed956c2e16742446880b0d176b147c5420771a2dfd99cfb7f63e31b0f7f63e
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


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join([
        "attribute",
        fact["entity_type"],
        _normalize(fact["entity_name"]),
        _normalize(fact["attribute"]),
    ])


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def make_run(source_id, content_hash, digest):
    rid = _run_id(source_id, content_hash, "m", "p", 1, digest)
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


def make_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "organization",
        "entity_name": "Acme",
        "attribute": "revenue",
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


def make_obs(run, message_id, value):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


CLAIM_KEY = "attribute|organization|acme|revenue"


def build(with_ceo2=False):
    r1 = make_run("pm.eml", "h1", "d1")
    r2 = make_run("ceo.eml", "h2", "d2")
    runs = [r1, r2]
    obs = [make_obs(r1, "m1", "8m"), make_obs(r2, "c1", "50m")]
    current = {"pm.eml": "h1", "ceo.eml": "h2"}
    if with_ceo2:
        r3 = make_run("ceo2.eml", "h3", "d3")
        runs.append(r3)
        obs.append(make_obs(r3, "c2", "8m"))
        current["ceo2.eml"] = "h3"
    return Ledger(runs=runs, observations=obs, events=[]), current


def run_detect(said, with_ceo2=False):
    ledger, current = build(with_ceo2)
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def the_claim(det):
    claims = [c for c in field(det, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(claims) == 1
    return claims[0]


def discs(det, kind):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == CLAIM_KEY and field(d, "kind") == kind
    ]


def first_said():
    return {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }


def test_different_speakers_give_value_conflict():
    det = run_detect(first_said())
    assert field(the_claim(det), "current_value") == "8m"
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "superseded"]
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["50m", "8m"]
    assert field(d, "suggested_check") == (
        "Different speakers give different values: 8m (pm.eml, 2024-03-09) and 50m (ceo.eml, 2024-03-02). "
        "Showing the newest. It may have changed, one may be wrong, or they may be about different things."
    )


def test_same_speaker_is_a_change():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    det = run_detect(said)
    sup = discs(det, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert discs(det, "value_conflict") == []
    assert field(the_claim(det), "current_value") == "8m"


def test_statement_without_speaker_is_never_a_change():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    det = run_detect(said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_none_speakers_give_value_conflict():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    det = run_detect(said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert field(the_claim(det), "current_value") == "8m"


def test_own_later_statement_agreeing_with_newest_is_a_change():
    said = first_said()
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    det = run_detect(said, with_ceo2=True)
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "value_conflict"]
    sup = discs(det, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert field(the_claim(det), "current_value") == "8m"