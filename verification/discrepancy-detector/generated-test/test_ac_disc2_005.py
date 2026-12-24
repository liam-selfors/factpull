# hotdocs-criterion: sha256:32d2ea354840cafe05532cccd12ac920ff626125b9dc317a27df819e2c601360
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
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _did(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _i(n):
    return _did("low_support", "entity|risk|" + n)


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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
    }


def _run(name, source_id, content_hash, model, started_at):
    rid = _run_id(source_id, content_hash, model, "p", 1, "digest-" + name)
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


def test_ac_disc2_005_status_and_audit_events():
    fact_ledger = _load_fact_ledger()
    root = str(_tool_root())

    ra = _run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z")
    rb = _run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z")
    rc = _run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z")
    rt = _run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z")
    runs = [ra, rb, rc, rt]

    def obs(run, fact):
        return {
            "observation_id": _observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fact_ledger.claim_key(fact),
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

    ledger = fact_ledger.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    det = discrepancy_detector.detect(ledger, current, now=now, repo_root=root)

    claims = field(det, "claims")
    c0 = claims[0]
    expected_c0 = {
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
    for name, value in expected_c0.items():
        assert field(c0, name) == value, name
    assert c0 == discrepancy_detector.Claim(**expected_c0)

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discs = field(det, "discrepancies")
    expected_discs = [
        (_i("x"), "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (_i("y"), "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (_i("z"), "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    assert len(discs) == len(expected_discs)
    for d, (did, ck, status, opened_at) in zip(discs, expected_discs):
        assert field(d, "kind") == "low_support"
        assert field(d, "discrepancy_id") == did
        assert field(d, "claim_key") == ck
        assert field(d, "status") == status
        assert field(d, "opened_at") == opened_at

    new_events = field(det, "new_events")
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == _i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None
    assert field(ev, "event_id") == _sha16(_i("w") + "|closed|" + now)