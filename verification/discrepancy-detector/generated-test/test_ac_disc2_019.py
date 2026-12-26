# hotdocs-criterion: sha256:389c45d45e35f22816b1821ff62dcf8c0cca7e88e1a145f229ef34026bb431b6
"""AC-DISC2-019: a later value is a change only when the same speaker said the earlier one.

Values are compared casefolded: the interface defines a value as
canonical(normalize(str(value))), and normalize casefolds, so "8M" may be
reported as "8m".

Nothing is loaded at collection time beyond the component itself: the
claim key is built from fact-ledger's documented key rule, and the ledger
is a dataclass with fact-ledger's documented Ledger fields.
"""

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

# fact-ledger claim_key for an attribute: "attribute", the entity type,
# the normalized name and the normalized attribute, joined with "|".
CLAIM_KEY = "attribute|organization|acme|revenue"


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": STARTED,
    }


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


def _obs(obs_id, run_id, source_id, message_id, value):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": CLAIM_KEY,
        "fact": _fact(source_id, value),
        "message_id": message_id,
    }


def _ledger(with_r3=False):
    runs = [_run("r1", "pm.eml", "h1"), _run("r2", "ceo.eml", "h2")]
    observations = [
        _obs("o1", "r1", "pm.eml", "m1", "8M"),
        _obs("o2", "r2", "ceo.eml", "c1", "50M"),
    ]
    if with_r3:
        runs.append(_run("r3", "ceo2.eml", "h3"))
        observations.append(_obs("o3", "r3", "ceo2.eml", "c2", "8M"))
    return Ledger(runs=runs, observations=observations, events=[])


def _current(with_r3=False):
    current = {"pm.eml": "h1", "ceo.eml": "h2"}
    if with_r3:
        current["ceo2.eml"] = "h3"
    return current


def _detect(said, with_r3=False):
    return discrepancy_detector.detect(
        _ledger(with_r3), _current(with_r3), now=NOW, said=said
    )


def _claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(matches) == 1, matches
    return matches[0]


def _discs(detection, kind):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == CLAIM_KEY and field(d, "kind") == kind
    ]


def _all_kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def _cf(text):
    return text.casefold() if isinstance(text, str) else text


FIRST_SAID = {
    "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
    "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
}


def test_different_speakers_give_open_value_conflict():
    detection = _detect(FIRST_SAID)
    assert _cf(field(_claim(detection), "current_value")) == "8m"
    assert "superseded" not in _all_kinds(detection)
    conflicts = _discs(detection, "value_conflict")
    assert len(conflicts) == 1
    vc = conflicts[0]
    assert field(vc, "status") == "open"
    assert [_cf(v) for v in field(vc, "values")] == ["50m", "8m"]
    expected = (
        "Different speakers give different values: 8M (pm.eml, 2024-03-09) and "
        "50M (ceo.eml, 2024-03-02). Showing the newest. It may have changed, one may "
        "be wrong, or they may be about different things."
    )
    assert _cf(field(vc, "suggested_check")) == _cf(expected)


def test_same_speaker_gives_accepted_superseded():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    detection = _detect(said)
    sup = _discs(detection, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert _discs(detection, "value_conflict") == []
    assert _cf(field(_claim(detection), "current_value")) == "8m"


def test_statement_without_speaker_is_never_a_change():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    detection = _detect(said)
    conflicts = _discs(detection, "value_conflict")
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "open"


def test_both_speakers_none_give_open_value_conflict():
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    detection = _detect(said)
    conflicts = _discs(detection, "value_conflict")
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "open"
    assert _cf(field(_claim(detection), "current_value")) == "8m"


def test_own_later_statement_agreeing_with_newest_is_a_change():
    said = dict(FIRST_SAID)
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    detection = _detect(said, with_r3=True)
    assert "value_conflict" not in _all_kinds(detection)
    sup = _discs(detection, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert _cf(field(_claim(detection), "current_value")) == "8m"