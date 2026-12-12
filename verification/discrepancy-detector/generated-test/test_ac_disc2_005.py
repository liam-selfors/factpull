# hotdocs-criterion: sha256:810e33dc7f0f51668cb633d0a8eb100495f480bdd729bab2f5dc5d8a4599ba70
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
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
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


def _attr_fact(name, attribute, value, source_id, confidence):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
    }


def _entity_fact(entity_type, name, source_id, confidence):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
    }


def test_ac_disc2_005_status_and_closing_events():
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)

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

    observations = [
        make_obs(ra, _attr_fact("Budget", "amount", "5k", "s", 0.9)),
        make_obs(rb, _attr_fact("Budget", "amount", "9k", "s", 0.9)),
        make_obs(rc, _attr_fact("Budget", "amount", "7k", "s", 0.9)),
        make_obs(rt, _entity_fact("risk", "Delay", "t", 0.9)),
        make_obs(rc, _entity_fact("risk", "X", "s", 0.5)),
        make_obs(rt, _entity_fact("risk", "Y", "t", 0.5)),
        make_obs(rt, _entity_fact("risk", "Z", "t", 0.5)),
    ]

    def i(n):
        return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)

    def make_event(did, action, at, value=None, fingerprint="true"):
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
        make_event(i("x"), "opened", "2026-12-01T00:00:00Z"),
        make_event(i("y"), "opened", "2026-12-02T00:00:00Z"),
        make_event(i("z"), "opened", "2026-12-03T00:00:00Z"),
        make_event(i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        make_event(i("w"), "opened", "2026-12-05T00:00:00Z"),
        make_event(i("v"), "opened", "2026-12-06T00:00:00Z"),
        make_event(i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}

    result = discrepancy_detector.detect(ledger, current, now="2026-12-09T12:00:00Z", repo_root=repo_root)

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
        (i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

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