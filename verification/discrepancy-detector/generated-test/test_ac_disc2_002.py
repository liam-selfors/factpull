# hotdocs-criterion: sha256:4336fe69110d413f1cb54023e5f42b82e8ddf2f4b4f03b40ef3f28882318172e
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    raw = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    raw = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


MODEL = "m"
PROMPT = "p"


def make_run(content_hash, pass_no, started_at, digest):
    rid = run_id("s", content_hash, MODEL, PROMPT, pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PROMPT,
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def evidence(confidence=0.9):
    return {
        "source_id": "s",
        "location": {"start": 0, "end": 1},
        "quote": "q",
        "confidence": confidence,
    }


def entity_fact(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(confidence),
    }


def attribute_fact(entity_type, name, attribute, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def relationship_fact(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(),
    }


def make_obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build(include_o8=True):
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r1, r2, r0]
    obs = {}
    obs["o0"] = make_obs(r0, attribute_fact("decision", "Case thickness", "value", "3 cm"))
    obs["o1"] = make_obs(r1, attribute_fact("decision", "Case thickness", "value", "2.5 cm"))
    obs["o2"] = make_obs(r2, attribute_fact("decision", "case thickness", "value", "2.5 cm"))
    obs["o3"] = make_obs(r1, entity_fact("action_item", "Write report"))
    obs["o4"] = make_obs(r1, attribute_fact("decision", "Case thickness", "value", "2 cm"))
    obs["o5"] = make_obs(r1, relationship_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
    obs["o6"] = make_obs(r2, relationship_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
    obs["o7"] = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    obs["o8"] = make_obs(r2, entity_fact("risk", "Yellow", 0.6))
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        names.append("o8")
    ledger = Ledger(runs=runs, observations=[obs[n] for n in names], events=[])
    return ledger, obs


def run_detect(ledger, repo_root):
    return discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )


CASE_KEY = claim_key(attribute_fact("decision", "Case thickness", "value", "x"))
REPORT_KEY = claim_key(entity_fact("action_item", "Write report"))
LCD_KEY = claim_key(relationship_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
YELLOW_KEY = claim_key(entity_fact("risk", "Yellow"))


def test_discrepancies_kinds_values_and_checks(tmp_path):
    ledger, obs = build(include_o8=True)
    detection = run_detect(ledger, tmp_path)
    discs = list(field(detection, "discrepancies"))

    summary = [
        (field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs
    ]
    assert summary == [
        ("value_conflict", "open", CASE_KEY),
        ("unstable", "open", REPORT_KEY),
        ("superseded", "accepted", LCD_KEY),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "value_conflict", field(vc, "claim_key")
    )
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != YELLOW_KEY for d in discs)


def test_single_pass_weak_entity_is_unstable_not_low_support(tmp_path):
    ledger, _ = build(include_o8=False)
    detection = run_detect(ledger, tmp_path)
    discs = list(field(detection, "discrepancies"))
    yellow_kinds = [field(d, "kind") for d in discs if field(d, "claim_key") == YELLOW_KEY]
    assert "low_support" not in yellow_kinds
    assert yellow_kinds == ["unstable"]