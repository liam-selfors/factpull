# hotdocs-criterion: sha256:ef3f3018e6c6d258e5c1067cdc46fc6f299b31d059d5ef6d165e1874dff2b151
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )


def _load_fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _evidence(source_id, confidence):
    return {
        "source_id": source_id,
        "location": None,
        "quote": "q",
        "confidence": confidence,
    }


def _attribute_fact(value, source_id, confidence):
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


def _entity_fact(name, source_id, confidence):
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


def test_ac_disc2_005_status_and_audit_events():
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    def make_run(name, source_id, content_hash, model, started_at):
        rid = fl.run_id(source_id, content_hash, model, "p", 1, "digest-" + name)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": model,
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + name,
            "started_at": started_at,
        }

    ra = make_run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z")
    rb = make_run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z")
    rc = make_run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z")
    rt = make_run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z")
    runs = [ra, rb, rc, rt]

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    observations = [
        make_obs(ra, _attribute_fact("5k", "s", 0.9)),
        make_obs(rb, _attribute_fact("9k", "s", 0.9)),
        make_obs(rc, _attribute_fact("7k", "s", 0.9)),
        make_obs(rt, _entity_fact("Delay", "t", 0.9)),
        make_obs(rc, _entity_fact("X", "s", 0.5)),
        make_obs(rt, _entity_fact("Y", "t", 0.5)),
        make_obs(rt, _entity_fact("Z", "t", 0.5)),
    ]

    def i(n):
        return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)

    def make_event(n, did, action, at, value=None, fingerprint="true"):
        return {
            "event_id": "ev" + str(n),
            "at": at,
            "discrepancy_id": did,
            "action": action,
            "actor": "rule:detector",
            "note": None,
            "value": value,
            "fingerprint": fingerprint,
        }

    events = [
        make_event(1, i("x"), "opened", "2026-12-01T00:00:00Z"),
        make_event(2, i("y"), "opened", "2026-12-02T00:00:00Z"),
        make_event(3, i("z"), "opened", "2026-12-03T00:00:00Z"),
        make_event(4, i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        make_event(5, i("w"), "opened", "2026-12-05T00:00:00Z"),
        make_event(6, i("v"), "opened", "2026-12-06T00:00:00Z"),
        make_event(7, i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    result = discrepancy_detector.detect(ledger, current, now=now, repo_root=repo_root)

    claims = list(field(result, "claims"))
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
    assert claims, "no claims returned"
    actual_claim = {name: field(claims[0], name) for name in expected_claim}
    assert actual_claim == expected_claim
    if not isinstance(claims[0], dict):
        assert claims[0] == discrepancy_detector.Claim(**expected_claim)

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = list(field(result, "discrepancies"))
    actual_disc = [
        (
            field(d, "discrepancy_id"),
            field(d, "kind"),
            field(d, "claim_key"),
            field(d, "status"),
            field(d, "opened_at"),
        )
        for d in discrepancies
    ]
    assert actual_disc == [
        (i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

    new_events = list(field(result, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None
    expected_event_id = hashlib.sha256(
        (i("w") + "|" + "closed" + "|" + now).encode("utf-8")
    ).hexdigest()[:16]
    assert field(ev, "event_id") == expected_event_id