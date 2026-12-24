# hotdocs-criterion: sha256:251a5c8e8c125327192ff2831ae70059202cec89d3db1f6ccc337256006e65ce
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
    return _sha16(
        run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value, confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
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


def _rel(name, relation, target_type, target_name, confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(confidence),
    }


def _make_run(content_hash, pass_no, started_at):
    digest = "d" + content_hash + str(pass_no)
    return {
        "run_id": _run_id("s", content_hash, "m", "p", pass_no, digest),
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


def test_ac_disc2_001_active_observations_claims_and_values():
    r0 = _make_run("h0", 1, "2026-12-01T10:00:00Z")
    r1 = _make_run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = _make_run("h1", 2, "2026-12-09T10:00:01Z")

    o0 = _obs(r0, _attr("Case thickness", "3 cm"))
    o1 = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o2 = _obs(r2, _attr("case thickness", "2.5 cm"))
    o3 = _obs(r1, _entity("action_item", "Write report"))
    o4 = _obs(r1, _attr("Case thickness", "2 cm"))
    o5 = _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = _obs(r1, _entity("risk", "Yellow", 0.6))
    o8 = _obs(r2, _entity("risk", "Yellow", 0.6))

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
        v for v in field(detection, "values") if field(v, "claim_key") == o1["claim_key"]
    ]
    assert [(field(v, "value"), field(v, "observations")) for v in ct_values] == [
        ("3 cm", 1),
        ("2.5 cm", 2),
        ("2 cm", 1),
    ]

    wr = claims[1]
    assert field(wr, "support") == 1
    assert field(wr, "runs") == 2