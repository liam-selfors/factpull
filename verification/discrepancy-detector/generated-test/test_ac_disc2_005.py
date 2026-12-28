# hotdocs-criterion: sha256:c9406bcee7dc1a9d9cc1057650bae1b8847601b43a8cb683f044e18aad7e2027
import hashlib

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def did(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def eid(discrepancy_id, action, at):
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def i(n):
    return did("low_support", "entity|risk|" + n)


def run(run_id, source, content_hash, model, started_at):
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


def evidence(source, confidence):
    return {"source_id": source, "location": None, "quote": "q", "confidence": confidence}


def attr_fact(value, source, confidence):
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
        "evidence": evidence(source, confidence),
    }


def entity_fact(name, source, confidence):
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
        "evidence": evidence(source, confidence),
    }


def obs(obs_id, run_id, claim_key, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": claim_key,
        "fact": fact,
        "message_id": None,
    }


def event(discrepancy_id, action, at, value=None, fingerprint="true"):
    return {
        "event_id": eid(discrepancy_id, action, at),
        "at": at,
        "discrepancy_id": discrepancy_id,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def make_ledger():
    import dataclasses

    runs = [
        run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z"),
        run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z"),
        run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z"),
        run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z"),
    ]
    budget = "attribute|decision|budget|amount"
    observations = [
        obs("oa", "ra", budget, attr_fact("5k", "s", 0.9)),
        obs("ob", "rb", budget, attr_fact("9k", "s", 0.9)),
        obs("oc", "rc", budget, attr_fact("7k", "s", 0.9)),
        obs("ot", "rt", "entity|risk|delay", entity_fact("Delay", "t", 0.9)),
        obs("ox", "rc", "entity|risk|x", entity_fact("X", "s", 0.5)),
        obs("oy", "rt", "entity|risk|y", entity_fact("Y", "t", 0.5)),
        obs("oz", "rt", "entity|risk|z", entity_fact("Z", "t", 0.5)),
    ]
    events = [
        event(i("x"), "opened", "2026-12-01T00:00:00Z"),
        event(i("y"), "opened", "2026-12-02T00:00:00Z"),
        event(i("z"), "opened", "2026-12-03T00:00:00Z"),
        event(i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        event(i("w"), "opened", "2026-12-05T00:00:00Z"),
        event(i("v"), "opened", "2026-12-06T00:00:00Z"),
        event(i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    return Ledger(runs=runs, observations=observations, events=events)


def test_ac_disc2_005_status_and_audit_events():
    ledger = make_ledger()
    current = {"s": "h1", "t": "t1"}
    det = discrepancy_detector.detect(ledger, current, now="2026-12-09T12:00:00Z")

    claims = field(det, "claims")
    expected = discrepancy_detector.Claim(
        claim_key="attribute|decision|budget|amount",
        kind="attribute",
        entity_type="decision",
        entity_name="Budget",
        subject="amount",
        target_name=None,
        current_value="7k",
        support=1,
        runs=1,
        first_seen="2026-12-09T09:00:00Z",
        last_seen="2026-12-09T11:00:00Z",
    )
    assert claims[0] == expected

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
        (i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

    new_events = field(det, "new_events")
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == "2026-12-09T12:00:00Z"
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None