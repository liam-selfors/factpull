# hotdocs-criterion: sha256:494b348de9ebfe986c811c590e2c5fa38191dedccb23bb1677130009f7a46c7f
import hashlib
import importlib.util
import os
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _i(name):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + name)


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


def _event(discrepancy_id, action, at, value=None, fingerprint="true"):
    return {
        "event_id": _sha16(discrepancy_id + "|" + action + "|" + at),
        "at": at,
        "discrepancy_id": discrepancy_id,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def test_ac_disc2_005_status_and_closing_events():
    fl = _load_fact_ledger()

    run_specs = [
        ("ra", "s", "h0", "m", "2026-12-09T09:00:00Z"),
        ("rb", "s", "h1", "m", "2026-12-09T10:00:00Z"),
        ("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z"),
        ("rt", "t", "t1", "m", "2026-12-09T10:00:00Z"),
    ]
    runs = {}
    run_list = []
    for label, source, chash, model, started in run_specs:
        rid = fl.run_id(source, chash, model, "p", 1, "digest-" + label)
        run = {
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
            "model": model,
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + label,
            "started_at": started,
        }
        runs[label] = run
        run_list.append(run)

    obs_specs = [
        ("ra", _attr_fact("s", "5k", 0.9)),
        ("rb", _attr_fact("s", "9k", 0.9)),
        ("rc", _attr_fact("s", "7k", 0.9)),
        ("rt", _entity_fact("t", "Delay", 0.9)),
        ("rc", _entity_fact("s", "X", 0.5)),
        ("rt", _entity_fact("t", "Y", 0.5)),
        ("rt", _entity_fact("t", "Z", 0.5)),
    ]
    observations = []
    for label, fact in obs_specs:
        rid = runs[label]["run_id"]
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })

    events = [
        _event(_i("x"), "opened", "2026-12-01T00:00:00Z"),
        _event(_i("y"), "opened", "2026-12-02T00:00:00Z"),
        _event(_i("z"), "opened", "2026-12-03T00:00:00Z"),
        _event(_i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        _event(_i("w"), "opened", "2026-12-05T00:00:00Z"),
        _event(_i("v"), "opened", "2026-12-06T00:00:00Z"),
        _event(_i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=run_list, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T12:00:00Z", repo_root=str(_tool_root())
    )

    claims = list(field(detection, "claims"))
    expected_first = discrepancy_detector.Claim(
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
    assert claims[0] == expected_first
    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 3
    expected = [
        ("x", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        ("y", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        ("z", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    for d, (n, key, status, opened_at) in zip(discrepancies, expected):
        assert field(d, "kind") == "low_support"
        assert field(d, "discrepancy_id") == _i(n)
        assert field(d, "claim_key") == key
        assert field(d, "status") == status
        assert field(d, "opened_at") == opened_at

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == _i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == "2026-12-09T12:00:00Z"
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None