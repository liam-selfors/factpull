# hotdocs-criterion: sha256:504322f6664bbcd64ff564ae7c5fd75f07bead3131b3b85363a09da50adf1e88
import dataclasses

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    )


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_obs(obs_id, run_id, source_id, value, message_id):
    fact = make_fact(source_id, value)
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


CLAIM_KEY = _claim_key(make_fact("march.eml", "2000"))


def first_ledger():
    runs = [make_run("r1", "march.eml", "h1"), make_run("r2", "january.eml", "h2")]
    obs = [
        make_obs("o1", "r1", "march.eml", "2000", "m1"),
        make_obs("o2", "r2", "january.eml", "1000", "j1"),
    ]
    return Ledger(runs=runs, observations=obs, events=[])


def third_ledger():
    runs = [
        make_run("r1", "march.eml", "h1"),
        make_run("r2", "january.eml", "h2"),
        make_run("r3", "notes.txt", "h3"),
    ]
    obs = [
        make_obs("o1", "r1", "march.eml", "2000", "m1"),
        make_obs("o2", "r2", "january.eml", "1000", "j1"),
        make_obs("o3", "r3", "notes.txt", "1500", None),
    ]
    return Ledger(runs=runs, observations=obs, events=[])


CURRENT = {"march.eml": "h1", "january.eml": "h2"}
CURRENT3 = {"march.eml": "h1", "january.eml": "h2", "notes.txt": "h3"}
SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def run_detect(ledger, current, said):
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def the_claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(matches) == 1
    return matches[0]


def discs(detection, kind=None):
    out = [d for d in field(detection, "discrepancies") if field(d, "claim_key") == CLAIM_KEY]
    if kind is not None:
        out = [d for d in out if field(d, "kind") == kind]
    return out


def all_kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def test_change_by_same_speaker_is_superseded():
    det = run_detect(first_ledger(), CURRENT, SAID)
    assert field(the_claim(det), "current_value") == "2000"
    assert "value_conflict" not in all_kinds(det)
    sup = discs(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_is_value_conflict():
    det = run_detect(first_ledger(), CURRENT, None)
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
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value."
        " (notes.txt has no date)"
    )


def test_same_month_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    det = run_detect(first_ledger(), CURRENT, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(the_claim(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    det = run_detect(first_ledger(), CURRENT, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    det = run_detect(first_ledger(), CURRENT, said)
    assert "value_conflict" not in all_kinds(det)
    assert field(the_claim(det), "current_value") == "2000"