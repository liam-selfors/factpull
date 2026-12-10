# hotdocs-criterion: sha256:f6210663c31bcd906ba9f9f4cc2bc988cabfc01bc7e9d98acfd2a0d384518a2d
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _load_fact_ledger(root):
    base = Path(root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run(name, source, content_hash, model, started_at):
    rid = _sha16("|".join([source, content_hash, model, "p", "1", "digest-" + name]))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + name,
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


def _obs(fl, run, fact):
    oid = _sha16(
        run["run_id"]
        + "|"
        + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _i(n):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)


def _event(eid, at, did, action, value=None, fingerprint="true"):
    return {
        "event_id": eid,
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def test_ac_disc2_005_status_and_closing_events():
    root = _tool_root()
    fl = _load_fact_ledger(root)

    ra = _run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z")
    rb = _run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z")
    rc = _run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z")
    rt = _run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z")

    observations = [
        _obs(fl, ra, _attr_fact("5k", "s", 0.9)),
        _obs(fl, rb, _attr_fact("9k", "s", 0.9)),
        _obs(fl, rc, _attr_fact("7k", "s", 0.9)),
        _obs(fl, rt, _entity_fact("Delay", "t", 0.9)),
        _obs(fl, rc, _entity_fact("X", "s", 0.5)),
        _obs(fl, rt, _entity_fact("Y", "t", 0.5)),
        _obs(fl, rt, _entity_fact("Z", "t", 0.5)),
    ]

    events = [
        _event("e1", "2026-12-01T00:00:00Z", _i("x"), "opened"),
        _event("e2", "2026-12-02T00:00:00Z", _i("y"), "opened"),
        _event("e3", "2026-12-03T00:00:00Z", _i("z"), "opened"),
        _event("e4", "2026-12-04T00:00:00Z", _i("z"), "resolved", value="true"),
        _event("e5", "2026-12-05T00:00:00Z", _i("w"), "opened"),
        _event("e6", "2026-12-06T00:00:00Z", _i("v"), "opened"),
        _event("e7", "2026-12-07T00:00:00Z", _i("v"), "closed", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=[ra, rb, rc, rt], observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    result = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T12:00:00Z", repo_root=str(root)
    )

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
    assert len(claims) >= 1
    for name, value in expected_claim.items():
        assert field(claims[0], name) == value, name

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = list(field(result, "discrepancies"))
    expected_discs = [
        ("x", "open", "2026-12-01T00:00:00Z"),
        ("y", "open", "2026-12-02T00:00:00Z"),
        ("z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    assert len(discrepancies) == len(expected_discs)
    for d, (n, status, opened_at) in zip(discrepancies, expected_discs):
        assert field(d, "kind") == "low_support"
        assert field(d, "claim_key") == "entity|risk|" + n
        assert field(d, "discrepancy_id") == _i(n)
        assert field(d, "status") == status
        assert field(d, "opened_at") == opened_at

    new_events = list(field(result, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == _i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == "2026-12-09T12:00:00Z"
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None