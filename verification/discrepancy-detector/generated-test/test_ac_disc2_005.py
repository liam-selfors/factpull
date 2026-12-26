# hotdocs-criterion: sha256:031324a62dc7932bd139d5abf52add2d2ebf7d3587a4a1adca0ddaa0a64ba0b7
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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


def _attr_fact(value, source):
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
        "evidence": _evidence(source, 0.9),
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


def _obs(fl, obs_id, run_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _i(n):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)


def _event(n, did, action, at, value=None, fingerprint="true"):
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


def test_ac_disc2_005_status_and_audit_events(tmp_path):
    fl = _fact_ledger()
    runs = [
        _run("ra", "s", "h0", "m", "2026-12-09T09:00:00Z"),
        _run("rb", "s", "h1", "m", "2026-12-09T10:00:00Z"),
        _run("rc", "s", "h1", "m2", "2026-12-09T11:00:00Z"),
        _run("rt", "t", "t1", "m", "2026-12-09T10:00:00Z"),
    ]
    observations = [
        _obs(fl, "oa", "ra", _attr_fact("5k", "s")),
        _obs(fl, "ob", "rb", _attr_fact("9k", "s")),
        _obs(fl, "oc", "rc", _attr_fact("7k", "s")),
        _obs(fl, "ot", "rt", _entity_fact("Delay", "t", 0.9)),
        _obs(fl, "ox", "rc", _entity_fact("X", "s", 0.5)),
        _obs(fl, "oy", "rt", _entity_fact("Y", "t", 0.5)),
        _obs(fl, "oz", "rt", _entity_fact("Z", "t", 0.5)),
    ]
    events = [
        _event(1, _i("x"), "opened", "2026-12-01T00:00:00Z"),
        _event(2, _i("y"), "opened", "2026-12-02T00:00:00Z"),
        _event(3, _i("z"), "opened", "2026-12-03T00:00:00Z"),
        _event(4, _i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        _event(5, _i("w"), "opened", "2026-12-05T00:00:00Z"),
        _event(6, _i("v"), "opened", "2026-12-06T00:00:00Z"),
        _event(7, _i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]
    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    result = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T12:00:00Z", repo_root=str(tmp_path)
    )

    claims = field(result, "claims")
    expected_claim = discrepancy_detector.Claim(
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
    got = [
        (
            field(d, "discrepancy_id"),
            field(d, "kind"),
            field(d, "claim_key"),
            field(d, "status"),
            field(d, "opened_at"),
        )
        for d in discrepancies
    ]
    assert got == [
        (_i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (_i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (_i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

    new_events = field(result, "new_events")
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == _i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == "2026-12-09T12:00:00Z"
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None