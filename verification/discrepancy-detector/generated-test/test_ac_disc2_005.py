# hotdocs-criterion: sha256:41c3e026a276438f40fde6dc58a7dcad910d59465e16d72919197f76b5e36e4a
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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fact(kind, entity_type, entity_name, attribute, value, source_id, confidence):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if kind == "attribute" else None,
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


def test_ac_disc2_005(tmp_path):
    fl = _fact_ledger()

    def make_run(name, source, chash, model, started_at):
        rid = fl.run_id(source, chash, model, "p", 1, "digest-" + name)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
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

    oa = make_obs(ra, _fact("attribute", "decision", "Budget", "amount", "5k", "s", 0.9))
    ob = make_obs(rb, _fact("attribute", "decision", "Budget", "amount", "9k", "s", 0.9))
    oc = make_obs(rc, _fact("attribute", "decision", "Budget", "amount", "7k", "s", 0.9))
    ot = make_obs(rt, _fact("entity", "risk", "Delay", None, None, "t", 0.9))
    ox = make_obs(rc, _fact("entity", "risk", "X", None, None, "s", 0.5))
    oy = make_obs(rt, _fact("entity", "risk", "Y", None, None, "t", 0.5))
    oz = make_obs(rt, _fact("entity", "risk", "Z", None, None, "t", 0.5))
    observations = [oa, ob, oc, ot, ox, oy, oz]

    def i(n):
        return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)

    def make_event(n, action, at, value=None, fingerprint="true"):
        did = i(n)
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

    events = [
        make_event("x", "opened", "2026-12-01T00:00:00Z"),
        make_event("y", "opened", "2026-12-02T00:00:00Z"),
        make_event("z", "opened", "2026-12-03T00:00:00Z"),
        make_event("z", "resolved", "2026-12-04T00:00:00Z", value="true"),
        make_event("w", "opened", "2026-12-05T00:00:00Z"),
        make_event("v", "opened", "2026-12-06T00:00:00Z"),
        make_event("v", "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    result = discrepancy_detector.detect(ledger, current, now=now, repo_root=str(tmp_path))

    claims = field(result, "claims")
    first = claims[0]
    expected = {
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
    for name, value in expected.items():
        assert field(first, name) == value, name
    assert first == discrepancy_detector.Claim(**expected)

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = field(result, "discrepancies")
    assert len(discrepancies) == 3
    want = [
        ("x", "open", "2026-12-01T00:00:00Z"),
        ("y", "open", "2026-12-02T00:00:00Z"),
        ("z", "resolved", "2026-12-03T00:00:00Z"),
    ]
    for d, (n, status, opened_at) in zip(discrepancies, want):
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
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None