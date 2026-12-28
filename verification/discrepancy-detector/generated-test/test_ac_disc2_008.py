# hotdocs-criterion: sha256:18e99d13f76006899cc139ffa5034f5a9a59b60996a1d47a07bd0d825af8a288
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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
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
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def entity_fact(entity_type, name, quote="q", confidence=0.9):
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
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def attribute_fact(entity_type, name, attribute, value, quote="q", confidence=0.9):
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
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def test_ac_disc2_008_dropped_claims_and_tie_on_value():
    run_specs = [
        ("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        ("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        ("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        ("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        ("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]
    runs = []
    rid = {}
    for name, chash, pass_no, started in run_specs:
        r = run_id("s", chash, "m", "p", pass_no, "digest-" + name)
        rid[name] = r
        runs.append({
            "run_id": r,
            "kind": "extract",
            "source_id": "s",
            "content_hash": chash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "digest-" + name,
            "started_at": started,
        })

    obs_specs = [
        ("k0", "p0", entity_fact("risk", "Ancient")),
        ("k1", "p1", entity_fact("risk", "Over budget", quote="point three")),
        ("k2", "p2", entity_fact("risk", "Over budget", quote="point three")),
        ("k3", "p1", attribute_fact("risk", "Over budget", "amount", "0.3")),
        ("k4", "p2", attribute_fact("risk", "Over budget", "amount", "0.3")),
        ("k5", "p1", entity_fact("decision", "Half seen")),
        ("k6", "p1", entity_fact("decision", "Kept")),
        ("k7", "p2", entity_fact("decision", "Kept")),
        ("k8", "c1", entity_fact("decision", "Kept")),
        ("k9", "c2", entity_fact("decision", "Kept")),
        ("k10", "c1", attribute_fact("decision", "Case", "material", "rubber")),
        ("k11", "c2", attribute_fact("decision", "Case", "material", "plastic")),
    ]
    observations = []
    oid = {}
    for name, run_name, fact in obs_specs:
        o = observation_id(rid[run_name], fact)
        oid[name] = o
        observations.append({
            "observation_id": o,
            "run_id": rid[run_name],
            "claim_key": claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    assert len(set(oid.values())) == len(oid)

    ledger = Ledger(runs=runs, observations=observations, events=[])

    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")

    claims = field(detection, "claims")
    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    expected_third = discrepancy_detector.Claim(
        claim_key="entity|risk|over budget",
        kind="entity",
        entity_type="risk",
        entity_name="Over budget",
        subject=None,
        target_name=None,
        current_value="true",
        support=0,
        runs=2,
        first_seen="2026-12-09T09:00:00Z",
        last_seen="2026-12-09T09:00:01Z",
    )
    assert claims[2] == expected_third

    assert field(claims[3], "current_value") == "0.3"
    assert field(claims[3], "support") == 0

    case = [c for c in claims if field(c, "entity_name") == "Case"]
    assert len(case) == 1
    assert field(case[0], "current_value") == "plastic"

    discs = field(detection, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discs[1]
    assert field(dropped, "discrepancy_id") == _sha16("dropped|entity|risk|over budget")
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [oid["k1"], oid["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        "Seen in every pass of the previous version of s but in none of the current one. "
        'Check whether "point three" was removed or missed.'
    )