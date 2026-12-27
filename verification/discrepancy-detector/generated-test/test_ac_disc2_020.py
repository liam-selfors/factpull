# hotdocs-criterion: sha256:719f9f5e46329c08b7eaf9b61d71b1c7feb8529c93a48923db3150f1c27aafda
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None) and Path(existing.__file__).resolve() == path.resolve():
        return existing
    return load_module(str(path), "fact_ledger")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def as_event(e):
    if isinstance(e, dict):
        return dict(e)
    return {k: getattr(e, k) for k in EVENT_FIELDS}


def make_run(run_id, source_id, content_hash, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + run_id,
        "started_at": started_at,
    }


def make_obs(fl, obs_id, run_id, source_id, message_id, value):
    fact = {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def make_event(event_id, at, did, action, actor, value, fingerprint):
    return {
        "event_id": event_id,
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": actor,
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def claim_of(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def discs_of(detection, kind, key):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == key
    ]


def test_ac_disc2_020_resolution_on_any_value_item_counts():
    fl = _fact_ledger()
    r1 = make_run("r1", "a", "ha", "2026-12-20T10:00:00Z")
    r2 = make_run("r2", "b", "hb", "2026-12-20T10:00:00Z")
    o1 = make_obs(fl, "o1", "r1", "a", "a1", "1000")
    o2 = make_obs(fl, "o2", "r2", "b", "b1", "2000")
    key = o1["claim_key"]
    assert o2["claim_key"] == key

    current = {"a": "ha", "b": "hb"}
    said = {
        "a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    names = {"pA": "Ann"}

    # Step 1: superseded, accepted
    ledger1 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=[])
    d1 = discrepancy_detector.detect(ledger1, current, now="2026-12-20T11:00:00Z", said=said, names={"pA": "Ann"})
    sup = discs_of(d1, "superseded", key)
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert field(sup[0], "suggested_check") == (
        "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. Confirm the earlier value no longer holds."
    )
    events1 = [as_event(e) for e in field(d1, "new_events")]
    assert any(e["action"] == "accepted" for e in events1)

    sup_id = discrepancy_detector.discrepancy_id("superseded", key)
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    low_id = discrepancy_detector.discrepancy_id("low_support", key)

    # Step 2: resolved on the superseded item
    res_sup = make_event("ev-res-sup", "2026-12-20T12:00:00Z", sup_id, "resolved", "person:liam", "1500", "1000|2000")
    events2 = events1 + [res_sup]
    ledger2 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=list(events2))
    d2 = discrepancy_detector.detect(ledger2, current, now="2026-12-20T13:00:00Z", said=said, names=names)
    assert field(claim_of(d2, key), "current_value") == "1500"
    sup2 = discs_of(d2, "superseded", key)
    assert len(sup2) == 1
    assert field(sup2[0], "status") == "resolved"
    events2 = events2 + [as_event(e) for e in field(d2, "new_events")]

    # Step 3: newer statement reopens as value_conflict
    r3 = make_run("r3", "c", "hc", "2026-12-21T09:00:00Z")
    o3 = make_obs(fl, "o3", "r3", "c", "c1", "2500")
    assert o3["claim_key"] == key
    current3 = {"a": "ha", "b": "hb", "c": "hc"}
    said3 = dict(said)
    said3["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    ledger3 = fl.Ledger(runs=[r1, r2, r3], observations=[o1, o2, o3], events=list(events2))
    d3 = discrepancy_detector.detect(ledger3, current3, now="2026-12-21T10:00:00Z", said=said3, names=names)
    vc3 = discs_of(d3, "value_conflict", key)
    assert len(vc3) == 1
    assert field(vc3[0], "status") == "open"
    assert field(vc3[0], "suggested_check") == (
        "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert field(claim_of(d3, key), "current_value") == "1500"
    events3 = events2 + [as_event(e) for e in field(d3, "new_events")]

    # Step 4: resolve the value_conflict; latest resolution wins
    res_vc = make_event("ev-res-vc", "2026-12-21T12:00:00Z", vc_id, "resolved", "person:liam", "2500", None)
    events4 = events3 + [res_vc]
    ledger4 = fl.Ledger(runs=[r1, r2, r3], observations=[o1, o2, o3], events=list(events4))
    d4 = discrepancy_detector.detect(ledger4, current3, now="2026-12-21T13:00:00Z", said=said3, names=names)
    assert field(claim_of(d4, key), "current_value") == "2500"
    assert not [d for d in discs_of(d4, "value_conflict", key) if field(d, "status") == "open"]

    # Step 5: instead, a resolution on the low_support item
    res_low = make_event("ev-res-low", "2026-12-20T12:00:00Z", low_id, "resolved", "person:liam", "1200", None)
    ledger5 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=events1 + [res_low])
    d5 = discrepancy_detector.detect(ledger5, current, now="2026-12-20T13:00:00Z", said=said, names=names)
    assert field(claim_of(d5, key), "current_value") == "1200"