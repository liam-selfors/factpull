# hotdocs-criterion: sha256:c127c2bcc446aec4db4bdb49494901deccb767a82936de727cbb942e0a44ad2a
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


def _normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(confidence):
    return {
        "source_id": "s",
        "location": {"start": 0, "end": 1},
        "quote": "q",
        "confidence": confidence,
    }


def _attr(entity_type, name, attribute, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _entity(entity_type, name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _rel(entity_type, name, relation, target_type, target_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _run(content_hash, pass_no, started_at, digest):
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


def _obs(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_active_observations_claims_and_values():
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z", "d2")

    f0 = _attr("decision", "Case thickness", "value", "3 cm")
    f1 = _attr("decision", "Case thickness", "value", "2.5 cm")
    f2 = _attr("decision", "case thickness", "value", "2.5 cm")
    f3 = _entity("action_item", "Write report")
    f4 = _attr("decision", "Case thickness", "value", "2 cm")
    f5 = _rel("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")
    f6 = _rel("decision", "Remove LCD", "supersedes", "decision", "Basic LCD")
    f7 = _entity("risk", "Yellow", confidence=0.6)
    f8 = _entity("risk", "Yellow", confidence=0.6)

    o0 = _obs(r0, f0)
    o1 = _obs(r1, f1)
    o2 = _obs(r2, f2)
    o3 = _obs(r1, f3)
    o4 = _obs(r1, f4)
    o5 = _obs(r1, f5)
    o6 = _obs(r2, f6)
    o7 = _obs(r1, f7)
    o8 = _obs(r2, f8)

    ledger = Ledger(
        runs=[r0, r1, r2],
        observations=[o0, o1, o2, o3, o4, o5, o6, o7, o8],
        events=[],
    )

    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")

    claims = list(field(detection, "claims"))
    keys = [field(c, "claim_key") for c in claims]
    assert keys == [o1["claim_key"], o3["claim_key"], o5["claim_key"], o7["claim_key"]]

    ct = claims[0]
    assert field(ct, "entity_name") == "Case thickness"
    assert field(ct, "subject") == "value"
    assert field(ct, "support") == 2
    assert field(ct, "runs") == 2
    assert field(ct, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(ct, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(ct, "current_value") == "2 cm"

    ct_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == o1["claim_key"]
    ]
    assert ct_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    wr = claims[1]
    assert field(wr, "support") == 1
    assert field(wr, "runs") == 2