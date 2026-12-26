# hotdocs-criterion: sha256:4a5345a02f86f647bfc912e7d6d3ac40f6384fa79ee805b9914e8ee13381346f
import dataclasses

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

# fact-ledger claim_key for an attribute: "attribute|<entity_type>|<normalized name>|<normalized attribute>"
CLAIM_KEY = "attribute|organization|acme|revenue"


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


def make_run(run_id, source_id, content_hash):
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


def make_obs(obs_id, run_id, source_id, message_id, value):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": CLAIM_KEY,
        "fact": make_fact(source_id, value),
        "message_id": message_id,
    }


def base_ledger(with_ceo2=False):
    runs = [make_run("r1", "pm.eml", "h1"), make_run("r2", "ceo.eml", "h2")]
    obs = [
        make_obs("o1", "r1", "pm.eml", "m1", "8M"),
        make_obs("o2", "r2", "ceo.eml", "c1", "50M"),
    ]
    current = {"pm.eml": "h1", "ceo.eml": "h2"}
    if with_ceo2:
        runs.append(make_run("r3", "ceo2.eml", "h3"))
        obs.append(make_obs("o3", "r3", "ceo2.eml", "c2", "8M"))
        current["ceo2.eml"] = "h3"
    return Ledger(runs=runs, observations=obs, events=[]), current


def run_detect(tmp_path, said, with_ceo2=False):
    ledger, current = base_ledger(with_ceo2)
    return discrepancy_detector.detect(
        ledger, current, now=NOW, said=said, repo_root=str(tmp_path)
    )


def the_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(claims) == 1, field(detection, "claims")
    return claims[0]


def claim_discs(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "claim_key") == CLAIM_KEY]


def kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def one_of_kind(detection, kind):
    found = [d for d in claim_discs(detection) if field(d, "kind") == kind]
    assert len(found) == 1, found
    return found[0]


def same_text(a, b):
    return str(a).casefold() == str(b).casefold()


FIRST_SAID = {
    "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
    "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
}


def test_different_speakers_give_open_value_conflict(tmp_path):
    detection = run_detect(tmp_path, FIRST_SAID)
    assert same_text(field(the_claim(detection), "current_value"), "8M")
    assert "superseded" not in kinds(detection)
    d = one_of_kind(detection, "value_conflict")
    assert field(d, "status") == "open"
    values = list(field(d, "values"))
    assert len(values) == 2
    assert same_text(values[0], "50M") and same_text(values[1], "8M")
    expected = (
        "Different speakers give different values: 8M (pm.eml, 2024-03-09) and 50M "
        "(ceo.eml, 2024-03-02). Showing the newest. It may have changed, one may be wrong, "
        "or they may be about different things."
    )
    assert same_text(field(d, "suggested_check"), expected)


def test_same_speaker_gives_superseded(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    detection = run_detect(tmp_path, said)
    assert "value_conflict" not in kinds(detection)
    d = one_of_kind(detection, "superseded")
    assert field(d, "status") == "accepted"
    assert same_text(field(the_claim(detection), "current_value"), "8M")


def test_missing_speaker_is_never_a_change(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    detection = run_detect(tmp_path, said)
    d = one_of_kind(detection, "value_conflict")
    assert field(d, "status") == "open"


def test_none_speakers_give_value_conflict(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    detection = run_detect(tmp_path, said)
    d = one_of_kind(detection, "value_conflict")
    assert field(d, "status") == "open"
    assert same_text(field(the_claim(detection), "current_value"), "8M")


def test_own_later_statement_agreeing_with_newest_is_a_change(tmp_path):
    said = dict(FIRST_SAID)
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    detection = run_detect(tmp_path, said, with_ceo2=True)
    assert "value_conflict" not in kinds(detection)
    d = one_of_kind(detection, "superseded")
    assert field(d, "status") == "accepted"
    assert same_text(field(the_claim(detection), "current_value"), "8M")