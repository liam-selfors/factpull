# hotdocs-criterion: sha256:7d9230217c2c11af35fdc6ed19721ebc85baed4885fb97c701d29027d47ea05e
import dataclasses
import hashlib
import importlib.util
import json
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


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _fact_ledger_path(base):
    flat = base / "fact_ledger.py"
    if flat.is_file():
        return flat
    pkg = base / "fact_ledger" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _load_fact_ledger():
    candidates = []
    candidates.append((Path(os.getcwd()), Path(os.getcwd()) / "gen" / "fact-ledger"))
    gen = _find_gen()
    if gen is not None:
        candidates.append((gen.parent, gen / "fact-ledger"))
    for root, base in candidates:
        path = _fact_ledger_path(base)
        if path is None:
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing, str(root)
        try:
            return load_module(str(path), "fact_ledger"), str(root)
        except Exception:
            continue
    return None, None


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    )


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    s = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    s = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


class _Env:
    def __init__(self):
        fl, root = _load_fact_ledger()
        self.fl = fl
        self.root = root

    def ledger(self, runs, observations, events):
        if self.fl is not None and hasattr(self.fl, "Ledger"):
            return self.fl.Ledger(runs=list(runs), observations=list(observations), events=list(events))
        return _FallbackLedger(runs=list(runs), observations=list(observations), events=list(events))

    def claim_key(self, fact):
        if self.fl is not None:
            return self.fl.claim_key(fact)
        return _claim_key(fact)

    def run_id(self, *args):
        if self.fl is not None:
            return self.fl.run_id(*args)
        return _run_id(*args)

    def observation_id(self, rid, fact):
        if self.fl is not None:
            return self.fl.observation_id(rid, fact)
        return _observation_id(rid, fact)

    def detect(self, ledger, current, **kw):
        if self.root is not None:
            kw["repo_root"] = self.root
        return discrepancy_detector.detect(ledger, current, **kw)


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
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_run(env, source_id, content_hash, started_at):
    rid = env.run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": started_at,
    }


def make_obs(env, run, value, message_id):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": env.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": env.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def make_event(discrepancy_id, action, actor, value, fingerprint, at):
    eid = hashlib.sha256((discrepancy_id + "|" + action + "|" + at + "|test").encode("utf-8")).hexdigest()[:16]
    return {
        "event_id": eid,
        "at": at,
        "discrepancy_id": discrepancy_id,
        "action": action,
        "actor": actor,
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def to_dict_event(e):
    if isinstance(e, dict):
        return dict(e)
    return {
        k: field(e, k)
        for k in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def claim_for(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def discs_for(detection, key, kind):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == kind
    ]


def test_ac_disc2_020_resolution_on_any_value_item_counts():
    env = _Env()
    r1 = make_run(env, "a", "ha", "2026-12-20T10:00:00Z")
    r2 = make_run(env, "b", "hb", "2026-12-20T10:00:00Z")
    o1 = make_obs(env, r1, "1000", "a1")
    o2 = make_obs(env, r2, "2000", "b1")
    key = o1["claim_key"]
    assert o2["claim_key"] == key

    said = {
        "a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    names = {"pA": "Ann"}
    current = {"a": "ha", "b": "hb"}

    # Step 1: superseded, accepted
    ledger1 = env.ledger([r1, r2], [o1, o2], [])
    det1 = env.detect(ledger1, current, now="2026-12-20T11:00:00Z", said=said, names=names)
    sup = discs_for(det1, key, "superseded")
    assert len(sup) == 1, field(det1, "discrepancies")
    assert field(sup[0], "status") == "accepted"
    assert field(sup[0], "suggested_check") == (
        "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. "
        "Confirm the earlier value no longer holds."
    )
    accepted_events = [to_dict_event(e) for e in field(det1, "new_events")]
    sup_id = discrepancy_detector.discrepancy_id("superseded", key)
    assert any(e["discrepancy_id"] == sup_id and e["action"] == "accepted" for e in accepted_events)

    # Step 2: resolved on the superseded item
    resolved_sup = make_event(
        sup_id, "resolved", "person:liam", "1500", "1000|2000", "2026-12-20T12:00:00Z"
    )
    events2 = accepted_events + [resolved_sup]
    ledger2 = env.ledger([r1, r2], [o1, o2], events2)
    det2 = env.detect(ledger2, current, now="2026-12-20T13:00:00Z", said=said, names=names)
    assert field(claim_for(det2, key), "current_value") == "1500"
    sup2 = discs_for(det2, key, "superseded")
    assert len(sup2) == 1, field(det2, "discrepancies")
    assert field(sup2[0], "status") == "resolved"
    events2_after = events2 + [to_dict_event(e) for e in field(det2, "new_events")]

    # Step 3: a newer statement reopens as value_conflict
    r3 = make_run(env, "c", "hc", "2026-12-21T09:00:00Z")
    o3 = make_obs(env, r3, "2500", "c1")
    assert o3["claim_key"] == key
    said3 = dict(said)
    said3["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    current3 = {"a": "ha", "b": "hb", "c": "hc"}
    ledger3 = env.ledger([r1, r2, r3], [o1, o2, o3], events2_after)
    det3 = env.detect(ledger3, current3, now="2026-12-21T10:00:00Z", said=said3, names=names)
    vc = discs_for(det3, key, "value_conflict")
    assert len(vc) == 1, field(det3, "discrepancies")
    assert field(vc[0], "status") == "open"
    assert field(vc[0], "suggested_check") == (
        "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert field(claim_for(det3, key), "current_value") == "1500"
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    events3 = events2_after + [to_dict_event(e) for e in field(det3, "new_events")]
    assert any(e["discrepancy_id"] == vc_id and e["action"] == "opened" for e in events3)

    # Step 4: resolved on the value_conflict; latest resolution wins
    resolved_vc = make_event(vc_id, "resolved", "person:liam", "2500", None, "2026-12-21T12:00:00Z")
    ledger4 = env.ledger([r1, r2, r3], [o1, o2, o3], events3 + [resolved_vc])
    det4 = env.detect(ledger4, current3, now="2026-12-21T13:00:00Z", said=said3, names=names)
    assert field(claim_for(det4, key), "current_value") == "2500"
    open_vc = [d for d in discs_for(det4, key, "value_conflict") if field(d, "status") == "open"]
    assert open_vc == []

    # Step 5: instead, resolved on the low_support item
    ls_id = discrepancy_detector.discrepancy_id("low_support", key)
    resolved_ls = make_event(ls_id, "resolved", "person:liam", "1200", None, "2026-12-20T12:00:00Z")
    ledger5 = env.ledger([r1, r2], [o1, o2], accepted_events + [resolved_ls])
    det5 = env.detect(ledger5, current, now="2026-12-20T13:00:00Z", said=said, names=names)
    assert field(claim_for(det5, key), "current_value") == "1200"