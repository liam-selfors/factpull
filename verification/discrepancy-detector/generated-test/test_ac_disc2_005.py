# hotdocs-criterion: sha256:1c0cea801a99250769076c5ea87c5ba3408a446289d9b21077da12c2f959c6ab
import importlib.util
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


def _load_fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(kind, entity_type, entity_name, source_id, confidence,
          attribute=None, value=None, value_type=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": confidence,
        },
    }


def test_ac_disc2_005_status_and_audit_events():
    repo_root = str(_tool_root())
    fl = _load_fact_ledger(repo_root)

    def make_run(name, source, content_hash, model, started_at):
        rid = fl.run_id(source, content_hash, model, "p", 1, "digest-" + name)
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

    def budget(run, value):
        return make_obs(run, _fact("attribute", "decision", "Budget", run["source_id"], 0.9,
                                   attribute="amount", value=value, value_type="string"))

    def risk(run, name, confidence):
        return make_obs(run, _fact("entity", "risk", name, run["source_id"], confidence))

    observations = [
        budget(ra, "5k"),
        budget(rb, "9k"),
        budget(rc, "7k"),
        risk(rt, "Delay", 0.9),
        risk(rc, "X", 0.5),
        risk(rt, "Y", 0.5),
        risk(rt, "Z", 0.5),
    ]

    def i(n):
        return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)

    counter = [0]

    def ev(n, action, at, value=None, fingerprint="true"):
        counter[0] += 1
        return {
            "event_id": "ev%016d" % counter[0],
            "at": at,
            "discrepancy_id": i(n),
            "action": action,
            "actor": "rule:detector",
            "note": None,
            "value": value,
            "fingerprint": fingerprint,
        }

    events = [
        ev("x", "opened", "2026-12-01T00:00:00Z"),
        ev("y", "opened", "2026-12-02T00:00:00Z"),
        ev("z", "opened", "2026-12-03T00:00:00Z"),
        ev("z", "resolved", "2026-12-04T00:00:00Z", value="true"),
        ev("w", "opened", "2026-12-05T00:00:00Z"),
        ev("v", "opened", "2026-12-06T00:00:00Z"),
        ev("v", "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T12:00:00Z", repo_root=repo_root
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
        ("x", "open", "2026-12-01T00:00:00Z"),
        ("y", "open", "2026-12-02T00:00:00Z"),
        ("z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    for d, (n, status, opened_at) in zip(discrepancies, expected):
        assert field(d, "kind") == "low_support"
        assert field(d, "claim_key") == "entity|risk|" + n
        assert field(d, "discrepancy_id") == i(n)
        assert field(d, "status") == status
        assert field(d, "opened_at") == opened_at

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    e = new_events[0]
    assert field(e, "discrepancy_id") == i("w")
    assert field(e, "action") == "closed"
    assert field(e, "actor") == "rule:detector"
    assert field(e, "at") == "2026-12-09T12:00:00Z"
    assert field(e, "note") == "no longer observed"
    assert field(e, "value") is None
    assert field(e, "fingerprint") is None