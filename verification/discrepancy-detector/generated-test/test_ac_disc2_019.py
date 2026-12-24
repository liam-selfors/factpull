# hotdocs-criterion: sha256:56ec0a272d160787a3a6b390f1ea65ae075b8713bdd4d5aaf0519e026a8ad3d1
"""AC-DISC2-019: a later value is a change only when the same speaker said the earlier one.

Covers: R-DISC2-006

Note: the interface states that a value is canonical(normalize(str(value))),
and normalize casefolds, so "8M" is reported as "8m". Values and the
suggested_check are therefore compared casefolded; everything else about
them is compared exactly.

The ledger records are built here exactly as the fact-ledger interface
documents them (claim_key, run_id, observation_id), so the test does not
need to load fact-ledger itself at collection time.
"""

import hashlib
import json
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _repo_root_kwargs():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return {"repo_root": str(p.parent)}
    except Exception:
        pass
    return {}


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])])


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def _fact(source_id, value):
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
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _run(source_id, content_hash, digest):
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


def _obs(run, value, message_id):
    fact = _fact(run["source_id"], value)
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _build(with_ceo2=False):
    r1 = _run("pm.eml", "h1", "d1")
    r2 = _run("ceo.eml", "h2", "d2")
    runs = [r1, r2]
    observations = [_obs(r1, "8M", "m1"), _obs(r2, "50M", "c1")]
    current = {"pm.eml": "h1", "ceo.eml": "h2"}
    if with_ceo2:
        r3 = _run("ceo2.eml", "h3", "d3")
        runs.append(r3)
        observations.append(_obs(r3, "8M", "c2"))
        current["ceo2.eml"] = "h3"
    ledger = Ledger(runs=runs, observations=observations, events=[])
    key = observations[0]["claim_key"]
    return ledger, current, key


def _detect(said, with_ceo2=False):
    ledger, current, key = _build(with_ceo2)
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said, **_repo_root_kwargs())
    claims = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    discs = [d for d in field(det, "discrepancies") if field(d, "claim_key") == key]
    return claims[0], discs


def _kinds(discs):
    return [(field(d, "kind"), field(d, "status")) for d in discs]


FIRST_SAID = {
    "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
    "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
}

EXPECTED_CHECK = (
    "Different speakers give different values: 8M (pm.eml, 2024-03-09) and 50M (ceo.eml, 2024-03-02). "
    "Showing the newest. It may have changed, one may be wrong, or they may be about different things."
)


def test_different_speakers_give_value_conflict():
    claim, discs = _detect(FIRST_SAID)
    assert str(field(claim, "current_value")).casefold() == "8m"
    assert all(field(d, "kind") != "superseded" for d in discs)
    conflicts = [d for d in discs if field(d, "kind") == "value_conflict"]
    assert len(conflicts) == 1
    vc = conflicts[0]
    assert field(vc, "status") == "open"
    assert [str(v).casefold() for v in field(vc, "values")] == ["50m", "8m"]
    assert field(vc, "suggested_check").casefold() == EXPECTED_CHECK.casefold()


def test_same_speaker_is_a_change():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    claim, discs = _detect(said)
    kinds = _kinds(discs)
    assert ("superseded", "accepted") in kinds
    assert all(k != "value_conflict" for k, _ in kinds)
    assert str(field(claim, "current_value")).casefold() == "8m"


def test_statement_without_speaker_is_never_a_change():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    claim, discs = _detect(said)
    assert ("value_conflict", "open") in _kinds(discs)


def test_both_speakers_none_give_value_conflict():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    claim, discs = _detect(said)
    assert ("value_conflict", "open") in _kinds(discs)
    assert str(field(claim, "current_value")).casefold() == "8m"


def test_own_later_statement_agreeing_with_newest_is_a_change():
    said = dict(FIRST_SAID)
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    claim, discs = _detect(said, with_ceo2=True)
    kinds = _kinds(discs)
    assert all(k != "value_conflict" for k, _ in kinds)
    assert ("superseded", "accepted") in kinds
    assert str(field(claim, "current_value")).casefold() == "8m"