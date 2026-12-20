# hotdocs-criterion: sha256:c69b5dccea4fd0a012b19fa6cc89f8a451b4a293fcbb02c29c3eb46418974efd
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


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def make_fact(kind, entity_type, entity_name, attribute=None, value=None, quote="q", confidence=0.9):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if value is not None else None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": None,
            "quote": quote,
            "confidence": confidence,
        },
    }


def make_run(content_hash, pass_no, started_at, digest):
    rid = _run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def make_obs(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build():
    p0 = make_run("h00", 1, "2026-12-09T08:00:00Z", "d-p0")
    p1 = make_run("h0", 1, "2026-12-09T09:00:00Z", "d-p1")
    p2 = make_run("h0", 2, "2026-12-09T09:00:01Z", "d-p2")
    c1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d-c1")
    c2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d-c2")
    runs = [p0, p1, p2, c1, c2]

    obs = [
        make_obs(p0, make_fact("entity", "risk", "Ancient")),
        make_obs(p1, make_fact("entity", "risk", "Over budget", quote="point three")),
        make_obs(p2, make_fact("entity", "risk", "Over budget", quote="point three")),
        make_obs(p1, make_fact("attribute", "risk", "Over budget", "amount", "0.3")),
        make_obs(p2, make_fact("attribute", "risk", "Over budget", "amount", "0.3")),
        make_obs(p1, make_fact("entity", "decision", "Half seen")),
        make_obs(p1, make_fact("entity", "decision", "Kept")),
        make_obs(p2, make_fact("entity", "decision", "Kept")),
        make_obs(c1, make_fact("entity", "decision", "Kept")),
        make_obs(c2, make_fact("entity", "decision", "Kept")),
        make_obs(c1, make_fact("attribute", "decision", "Case", "material", "rubber")),
        make_obs(c2, make_fact("attribute", "decision", "Case", "material", "plastic")),
    ]
    ledger = Ledger(runs=runs, observations=obs, events=[])
    return ledger, obs


def test_ac_disc2_008_dropped_claims_and_discrepancies():
    ledger, obs = build()
    result = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")
    claims = list(field(result, "claims"))

    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    third = claims[2]
    expected_third = {
        "claim_key": "entity|risk|over budget",
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": "Over budget",
        "subject": None,
        "target_name": None,
        "current_value": "true",
        "support": 0,
        "runs": 2,
        "first_seen": "2026-12-09T09:00:00Z",
        "last_seen": "2026-12-09T09:00:01Z",
    }
    for name, want in expected_third.items():
        assert field(third, name) == want, name

    claim_cls = getattr(discrepancy_detector, "Claim", None)
    if claim_cls is not None and not isinstance(third, dict):
        assert third == claim_cls(**expected_third)

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case = claims[1]
    assert field(case, "entity_name") == "Case"
    assert field(case, "current_value") == "plastic"

    discs = list(field(result, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discs[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [
        obs[1]["observation_id"],
        obs[2]["observation_id"],
    ]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )