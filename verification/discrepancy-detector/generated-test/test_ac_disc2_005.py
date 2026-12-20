# hotdocs-criterion: sha256:647299245b206e4a16b5b32b7a5fb836ddae4a3589724d23d7ba7ebdb8234ea0
import dataclasses
import hashlib
import json

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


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
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(source_id, confidence):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence}


def _attr_fact(source_id, value, confidence):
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
        "evidence": _evidence(source_id, confidence),
    }


def _entity_fact(source_id, name, confidence):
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
        "evidence": _evidence(source_id, confidence),
    }


def _i(n):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)


def _event(did, action, at, value=None, fingerprint="true"):
    return {
        "event_id": _sha16(did + "|" + action + "|" + at),
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def _build_ledger():
    def run(name, source, chash, model, started):
        return {
            "run_id": _run_id(source, chash, model, "p", 1, "digest-" + name),
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
            "model": model,
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + name,
            "started_at": started,
        }

    ra = run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z")
    rb = run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z")
    rc = run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z")
    rt = run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z")

    def obs(r, fact):
        return {
            "observation_id": _observation_id(r["run_id"], fact),
            "run_id": r["run_id"],
            "claim_key": _claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    observations = [
        obs(ra, _attr_fact("s", "5k", 0.9)),
        obs(rb, _attr_fact("s", "9k", 0.9)),
        obs(rc, _attr_fact("s", "7k", 0.9)),
        obs(rt, _entity_fact("t", "Delay", 0.9)),
        obs(rc, _entity_fact("s", "X", 0.5)),
        obs(rt, _entity_fact("t", "Y", 0.5)),
        obs(rt, _entity_fact("t", "Z", 0.5)),
    ]

    events = [
        _event(_i("x"), "opened", "2026-12-01T00:00:00Z"),
        _event(_i("y"), "opened", "2026-12-02T00:00:00Z"),
        _event(_i("z"), "opened", "2026-12-03T00:00:00Z"),
        _event(_i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        _event(_i("w"), "opened", "2026-12-05T00:00:00Z"),
        _event(_i("v"), "opened", "2026-12-06T00:00:00Z"),
        _event(_i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    return Ledger(runs=[ra, rb, rc, rt], observations=observations, events=events)


def test_ac_disc2_005_status_and_closing_events():
    ledger = _build_ledger()
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    det = discrepancy_detector.detect(ledger, current, now=now)

    claims = field(det, "claims")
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
    assert claims[0] == discrepancy_detector.Claim(**expected_claim)

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discs = field(det, "discrepancies")
    got = [
        (
            field(d, "discrepancy_id"),
            field(d, "kind"),
            field(d, "claim_key"),
            field(d, "status"),
            field(d, "opened_at"),
        )
        for d in discs
    ]
    assert got == [
        (_i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (_i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (_i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

    new_events = field(det, "new_events")
    assert len(new_events) == 1
    ev = new_events[0]
    w = _i("w")
    assert field(ev, "discrepancy_id") == w
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None
    assert field(ev, "event_id") == _sha16(w + "|closed|" + now)