# hotdocs-criterion: sha256:24230d1f345be5ab6b4353968da9a1624c0bf61cc3ba4d2d742353788610e5b8
import importlib.util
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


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


def _event(event_id, at, discrepancy_id, action, value=None, fingerprint="true"):
    return {
        "event_id": event_id,
        "at": at,
        "discrepancy_id": discrepancy_id,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def test_ac_disc2_005_status_and_audit_events(tmp_path):
    fl = _fact_ledger()
    dd = discrepancy_detector

    runs = [
        _run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z"),
        _run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z"),
        _run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z"),
        _run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z"),
    ]
    source_of = {r["run_id"]: r["source_id"] for r in runs}

    specs = [
        ("oa", "ra", _attr_fact("5k", source_of["ra"], 0.9)),
        ("ob", "rb", _attr_fact("9k", source_of["rb"], 0.9)),
        ("oc", "rc", _attr_fact("7k", source_of["rc"], 0.9)),
        ("ot", "rt", _entity_fact("Delay", source_of["rt"], 0.9)),
        ("ox", "rc", _entity_fact("X", source_of["rc"], 0.5)),
        ("oy", "rt", _entity_fact("Y", source_of["rt"], 0.5)),
        ("oz", "rt", _entity_fact("Z", source_of["rt"], 0.5)),
    ]
    observations = [
        {
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        for oid, rid, fact in specs
    ]

    def i(n):
        return dd.discrepancy_id("low_support", "entity|risk|" + n)

    events = [
        _event("e1", "2026-12-01T00:00:00Z", i("x"), "opened"),
        _event("e2", "2026-12-02T00:00:00Z", i("y"), "opened"),
        _event("e3", "2026-12-03T00:00:00Z", i("z"), "opened"),
        _event("e4", "2026-12-04T00:00:00Z", i("z"), "resolved", value="true"),
        _event("e5", "2026-12-05T00:00:00Z", i("w"), "opened"),
        _event("e6", "2026-12-06T00:00:00Z", i("v"), "opened"),
        _event("e7", "2026-12-07T00:00:00Z", i("v"), "closed", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    result = dd.detect(ledger, current, now="2026-12-09T12:00:00Z", repo_root=str(tmp_path))

    claims = field(result, "claims")
    expected_claim = dd.Claim(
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
    assert claims[0] == expected_claim

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = field(result, "discrepancies")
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

    new_events = field(result, "new_events")
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == "2026-12-09T12:00:00Z"
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None