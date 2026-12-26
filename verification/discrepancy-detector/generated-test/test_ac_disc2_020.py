# hotdocs-criterion: sha256:fd90a7569466030fe152d68ff7ce6b68beacb07cf9bcb62fb7cc578e240d021f
import dataclasses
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    candidates = []
    try:
        candidates.append(Path(os.getcwd()) / "gen" / "fact-ledger")
    except Exception:
        pass
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in candidates:
        try:
            path = base / "fact_ledger.py"
            if not path.is_file():
                path = base / "fact_ledger" / "__init__.py"
            if not path.is_file():
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None:
                f = getattr(existing, "__file__", None)
                if f and os.path.realpath(f) == os.path.realpath(str(path)):
                    return existing.Ledger
            return load_module(str(path), "fact_ledger").Ledger
        except Exception:
            continue
    return _LocalLedger


MODEL = "m"
PV = "p"
EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def make_run(source_id, content_hash, started_at):
    digest = "digest-" + source_id
    rid = _h16("|".join([source_id, content_hash, MODEL, PV, "1", digest]))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PV,
        "pass_no": 1,
        "output_digest": digest,
        "started_at": started_at,
    }


def make_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_obs(run, message_id, value):
    fact = make_fact(run["source_id"], value)
    oid = _h16(run["run_id"] + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def as_event(ev):
    if isinstance(ev, dict):
        return dict(ev)
    return {k: getattr(ev, k) for k in EVENT_KEYS}


def make_event(event_id, at, did, action, value, fingerprint):
    return {
        "event_id": event_id,
        "at": at,
        "discrepancy_id": did,
        "action": action,
        "actor": "person:liam",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def ledger(runs, observations, events):
    cls = _ledger_class()
    return cls(runs=list(runs), observations=list(observations), events=list(events))


def claim_of(det, key):
    found = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def discs(det, key, kind):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == kind
    ]


def test_ac_disc2_020_resolved_value_on_any_value_item():
    r1 = make_run("a", "ha", "2026-12-20T10:00:00Z")
    r2 = make_run("b", "hb", "2026-12-20T10:00:00Z")
    o1 = make_obs(r1, "a1", "1000")
    o2 = make_obs(r2, "b1", "2000")
    key = o1["claim_key"]
    assert o2["claim_key"] == key
    current = {"a": "ha", "b": "hb"}
    S = {
        "a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    names = {"pA": "Ann"}
    sup_id = discrepancy_detector.discrepancy_id("superseded", key)
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    ls_id = discrepancy_detector.discrepancy_id("low_support", key)

    # Step 1
    det1 = discrepancy_detector.detect(
        ledger([r1, r2], [o1, o2], []), current, now="2026-12-20T11:00:00Z",
        said=S, names=names,
    )
    sups = discs(det1, key, "superseded")
    assert len(sups) == 1
    assert field(sups[0], "status") == "accepted"
    assert field(sups[0], "suggested_check") == (
        "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. "
        "Confirm the earlier value no longer holds."
    )
    accepted = [
        as_event(e) for e in field(det1, "new_events")
        if field(e, "discrepancy_id") == sup_id and field(e, "action") == "accepted"
    ]
    assert len(accepted) == 1
    accepted_ev = accepted[0]

    # Step 2
    resolved_sup = make_event(
        "e000000000000001", "2026-12-20T12:00:00Z", sup_id, "resolved", "1500", "1000|2000"
    )
    events2 = [accepted_ev, resolved_sup]
    det2 = discrepancy_detector.detect(
        ledger([r1, r2], [o1, o2], events2), current, now="2026-12-20T13:00:00Z",
        said=S, names=names,
    )
    assert field(claim_of(det2, key), "current_value") == "1500"
    sups2 = discs(det2, key, "superseded")
    assert len(sups2) == 1
    assert field(sups2[0], "status") == "resolved"

    # Step 3
    r3 = make_run("c", "hc", "2026-12-21T09:00:00Z")
    o3 = make_obs(r3, "c1", "2500")
    assert o3["claim_key"] == key
    current3 = {"a": "ha", "b": "hb", "c": "hc"}
    S3 = dict(S)
    S3["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    det3 = discrepancy_detector.detect(
        ledger([r1, r2, r3], [o1, o2, o3], events2), current3, now="2026-12-21T10:00:00Z",
        said=S3, names=names,
    )
    vcs = discs(det3, key, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check") == (
        "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert field(claim_of(det3, key), "current_value") == "1500"
    opened = [
        as_event(e) for e in field(det3, "new_events")
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "opened"
    ]
    assert len(opened) == 1
    opened_ev = opened[0]

    # Step 4
    resolved_vc = make_event(
        "e000000000000002", "2026-12-21T12:00:00Z", vc_id, "resolved", "2500",
        opened_ev.get("fingerprint"),
    )
    events4 = events2 + [opened_ev, resolved_vc]
    det4 = discrepancy_detector.detect(
        ledger([r1, r2, r3], [o1, o2, o3], events4), current3, now="2026-12-21T13:00:00Z",
        said=S3, names=names,
    )
    assert field(claim_of(det4, key), "current_value") == "2500"
    assert not [d for d in discs(det4, key, "value_conflict") if field(d, "status") == "open"]

    # Step 5: instead of the superseded resolution, a low_support resolution
    resolved_ls = make_event(
        "e000000000000003", "2026-12-20T12:00:00Z", ls_id, "resolved", "1200", None
    )
    det5 = discrepancy_detector.detect(
        ledger([r1, r2], [o1, o2], [accepted_ev, resolved_ls]), current,
        now="2026-12-20T13:00:00Z", said=S, names=names,
    )
    assert field(claim_of(det5, key), "current_value") == "1200"