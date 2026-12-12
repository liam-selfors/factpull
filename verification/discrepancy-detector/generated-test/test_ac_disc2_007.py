# hotdocs-criterion: sha256:2a529f790e3626d7e178240c044243f30dc270725b57e96c8d742e6c216ff412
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


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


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
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


EVIDENCE = {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity(etype, name):
    return {
        "kind": "entity",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(EVIDENCE),
    }


def attribute(etype, name, attr, value):
    return {
        "kind": "attribute",
        "entity_type": etype,
        "entity_name": name,
        "attribute": attr,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(EVIDENCE),
    }


def relationship(etype, name, relation, ttype, tname):
    return {
        "kind": "relationship",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": ttype,
        "target_name": tname,
        "relation": relation,
        "evidence": dict(EVIDENCE),
    }


def make_run(pass_no, started_at):
    digest = "digest" + str(pass_no)
    rid = run_id("s", "h", "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def make_obs(run, fact, extra=None):
    if extra:
        fact = dict(fact)
        fact.update(extra)
    obs = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if extra:
        obs.update(extra)
    return obs


VC_KEY = "attribute|decision|case|material"


def build_ledger(include_reopened):
    r1 = make_run(1, "2026-12-09T10:00:00Z")
    r2 = make_run(2, "2026-12-09T10:00:01Z")
    observations = [
        make_obs(r1, entity("risk", "Delay")),
        make_obs(r1, attribute("risk", "Delay", "cost", "5k")),
        make_obs(r1, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        make_obs(r2, relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        make_obs(r1, relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        make_obs(r1, entity("person", "Bo")),
        make_obs(r1, entity("person", "Cy"), {"entity_key": "entity|person|cyrus"}),
        make_obs(r1, entity("person", "Cyrus")),
        make_obs(r2, entity("person", "Cyrus")),
        make_obs(
            r1,
            relationship("action_item", "Plan", "informs", "person", "Cyrus"),
            {"target_key": "entity|person|cy"},
        ),
        make_obs(r1, attribute("decision", "Case", "material", "plastic")),
        make_obs(r2, attribute("decision", "Case", "material", "rubber")),
    ]
    assert observations[6]["claim_key"] == "entity|person|cy"
    assert observations[10]["claim_key"] == VC_KEY
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", VC_KEY)
    events = [
        {
            "event_id": "e1",
            "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": vc_id,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e2",
            "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": vc_id,
            "action": "resolved",
            "actor": "person:liam",
            "note": None,
            "value": "rubber",
            "fingerprint": "plastic|rubber",
        },
    ]
    if include_reopened:
        events.append(
            {
                "event_id": "e3",
                "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": vc_id,
                "action": "reopened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "metal|plastic",
            }
        )
    return Ledger(runs=[r1, r2], observations=observations, events=events), vc_id


def run_detect(include_reopened, repo_root):
    ledger, vc_id = build_ledger(include_reopened)
    det = discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )
    return det, vc_id


def claim_for(det, key):
    found = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def test_unstable_suppression_and_reopened_resolution(tmp_path):
    det, vc_id = run_detect(True, tmp_path)
    discs = field(det, "discrepancies")

    unstable = [d for d in discs if field(d, "kind") == "unstable"]
    keys = [field(d, "claim_key") for d in unstable]
    assert keys == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]
    for d in unstable:
        assert field(d, "discrepancy_id") == discrepancy_detector.discrepancy_id(
            "unstable", field(d, "claim_key")
        )

    a2_key = "attribute|risk|delay|cost"
    a5_key = "relationship|action_item|plan|raised_by|person|bo"
    a10_key = "relationship|action_item|plan|informs|person|cyrus"
    for key in (a2_key, a5_key, a10_key):
        assert key not in keys

    case = claim_for(det, VC_KEY)
    assert field(case, "current_value") == "plastic"

    vcs = [d for d in discs if field(d, "kind") == "value_conflict" and field(d, "claim_key") == VC_KEY]
    assert len(vcs) == 1
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert field(vcs[0], "status") == "open"

    for ev in field(det, "new_events"):
        assert field(ev, "discrepancy_id") != vc_id


def test_without_reopened_event_resolution_holds(tmp_path):
    det, vc_id = run_detect(False, tmp_path)
    discs = field(det, "discrepancies")
    vcs = [d for d in discs if field(d, "kind") == "value_conflict" and field(d, "claim_key") == VC_KEY]
    assert len(vcs) == 1
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert field(vcs[0], "status") == "resolved"
    case = claim_for(det, VC_KEY)
    assert field(case, "current_value") == "rubber"