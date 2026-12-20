# hotdocs-criterion: sha256:54062ceb7309165922058a4748d94c1f883cab44f14a3164e97d62861b4f6daa
"""AC-DISC2-005: detect sets discrepancy status and returns audit events (R-DISC2-003)."""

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


def _observation_id(run_id, fact):
    payload = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _run(run_id, source, content_hash, model, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def _evidence(source, confidence):
    return {"source_id": source, "location": None, "quote": "q", "confidence": confidence}


def _attr_fact(value, source, confidence):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Budget",
        "attribute": "amount",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source, confidence),
    }


def _entity_fact(name, source, confidence):
    return {
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source, confidence),
    }


def _obs(run_id, fact):
    return {
        "observation_id": _observation_id(run_id, fact),
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def i(n):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)


def _event(did, action, at, fingerprint="true", value=None):
    return {
        "event_id": hashlib.sha256((did + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16],
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def _build_ledger():
    runs = [
        _run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z"),
        _run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z"),
        _run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z"),
        _run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z"),
    ]
    observations = [
        _obs("ra", _attr_fact("5k", "s", 0.9)),
        _obs("rb", _attr_fact("9k", "s", 0.9)),
        _obs("rc", _attr_fact("7k", "s", 0.9)),
        _obs("rt", _entity_fact("Delay", "t", 0.9)),
        _obs("rc", _entity_fact("X", "s", 0.5)),
        _obs("rt", _entity_fact("Y", "t", 0.5)),
        _obs("rt", _entity_fact("Z", "t", 0.5)),
    ]
    events = [
        _event(i("x"), "opened", "2026-12-01T00:00:00Z"),
        _event(i("y"), "opened", "2026-12-02T00:00:00Z"),
        _event(i("z"), "opened", "2026-12-03T00:00:00Z"),
        _event(i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        _event(i("w"), "opened", "2026-12-05T00:00:00Z"),
        _event(i("v"), "opened", "2026-12-06T00:00:00Z"),
        _event(i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]
    return Ledger(runs=runs, observations=observations, events=events)


def test_ac_disc2_005_status_and_audit_events(tmp_path):
    ledger = _build_ledger()
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    detection = discrepancy_detector.detect(ledger, current, now=now, repo_root=str(tmp_path))

    claims = list(field(detection, "claims"))
    assert len(claims) >= 1
    expected_claim = {
        "claim_key": "attribute|decision|budget|amount",
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Budget",
        "subject": "amount",
        "target_name": None,
        "current_value": "7k",
        "support": 1,
        "runs": 1,
        "first_seen": "2026-12-09T09:00:00Z",
        "last_seen": "2026-12-09T11:00:00Z",
    }
    for name, want in expected_claim.items():
        assert field(claims[0], name) == want, name

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = list(field(detection, "discrepancies"))
    expected = [
        ("x", "open", "2026-12-01T00:00:00Z"),
        ("y", "open", "2026-12-02T00:00:00Z"),
        ("z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    assert len(discrepancies) == len(expected)
    for d, (n, status, opened_at) in zip(discrepancies, expected):
        assert field(d, "kind") == "low_support"
        assert field(d, "claim_key") == "entity|risk|" + n
        assert field(d, "discrepancy_id") == i(n)
        assert field(d, "status") == status
        assert field(d, "opened_at") == opened_at

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None