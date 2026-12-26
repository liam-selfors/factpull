# hotdocs-criterion: sha256:bad26855776d0883056fbac1f5d08996263d784e7c2a8220da48ebf52df54a3f
import dataclasses
import hashlib
import importlib.util
import json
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


def find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    return None


def find_fact_ledger_path(gen):
    if gen is None:
        return None
    base = gen / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        return base / "fact_ledger.py"
    if (base / "fact_ledger" / "__init__.py").is_file():
        return base / "fact_ledger" / "__init__.py"
    return None


class _LocalFactLedger:
    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    @staticmethod
    def normalize(text):
        if text is None:
            return ""
        return " ".join(str(text).casefold().split())

    @staticmethod
    def claim_key(fact):
        n = _LocalFactLedger.normalize
        kind = fact["kind"]
        if kind == "entity":
            parts = ["entity", fact["entity_type"], n(fact["entity_name"])]
        elif kind == "attribute":
            parts = ["attribute", fact["entity_type"], n(fact["entity_name"]), n(fact["attribute"])]
        else:
            parts = ["relationship", fact["entity_type"], n(fact["entity_name"]), n(fact["relation"]),
                     fact["target_type"], n(fact["target_name"])]
        return "|".join(parts)

    @staticmethod
    def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
        s = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def observation_id(run_id, fact):
        s = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def load_fact_ledger(gen):
    path = find_fact_ledger_path(gen)
    if path is None:
        return _LocalFactLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), "fact_ledger")


EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def as_event_dict(ev):
    return {k: field(ev, k) for k in EVENT_KEYS}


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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_run(fl, source_id, content_hash, started_at):
    rid = fl.run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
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


def make_obs(fl, run, value, message_id):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def claim_of(detection, ck):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == ck]
    assert len(found) == 1, found
    return found[0]


def discs_of(detection, ck, kind):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == ck and field(d, "kind") == kind
    ]


def test_ac_disc2_020_resolution_on_any_value_item_counts():
    gen = find_gen()
    repo_root = str(gen.parent) if gen is not None else "."
    fl = load_fact_ledger(gen)
    names = {"pA": "Ann"}

    r1 = make_run(fl, "a", "ha", "2026-12-20T10:00:00Z")
    r2 = make_run(fl, "b", "hb", "2026-12-20T10:00:00Z")
    o1 = make_obs(fl, r1, "1000", "a1")
    o2 = make_obs(fl, r2, "2000", "b1")
    ck = o1["claim_key"]
    assert o2["claim_key"] == ck

    current = {"a": "ha", "b": "hb"}
    said = {
        "a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }

    # Step 1: superseded, accepted
    ledger1 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=[])
    det1 = discrepancy_detector.detect(
        ledger1, current, now="2026-12-20T11:00:00Z", said=said, names=dict(names), repo_root=repo_root
    )
    sup = discs_of(det1, ck, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert field(sup[0], "suggested_check") == (
        "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. Confirm the earlier value no longer holds."
    )
    events1 = [as_event_dict(e) for e in field(det1, "new_events")]
    sup_id = discrepancy_detector.discrepancy_id("superseded", ck)
    assert any(e["discrepancy_id"] == sup_id and e["action"] == "accepted" for e in events1)

    # Step 2: resolved on superseded item
    resolved_sup = {
        "event_id": "evt-resolved-sup",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": sup_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "1500",
        "fingerprint": "1000|2000",
    }
    events2 = events1 + [resolved_sup]
    ledger2 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=list(events2))
    det2 = discrepancy_detector.detect(
        ledger2, current, now="2026-12-20T13:00:00Z", said=said, names=dict(names), repo_root=repo_root
    )
    assert field(claim_of(det2, ck), "current_value") == "1500"
    sup2 = discs_of(det2, ck, "superseded")
    assert len(sup2) == 1
    assert field(sup2[0], "status") == "resolved"
    events2 = events2 + [as_event_dict(e) for e in field(det2, "new_events")]

    # Step 3: a newer statement reopens the value_conflict
    r3 = make_run(fl, "c", "hc", "2026-12-21T09:00:00Z")
    o3 = make_obs(fl, r3, "2500", "c1")
    assert o3["claim_key"] == ck
    current3 = {"a": "ha", "b": "hb", "c": "hc"}
    said3 = dict(said)
    said3["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    ledger3 = fl.Ledger(runs=[r1, r2, r3], observations=[o1, o2, o3], events=list(events2))
    det3 = discrepancy_detector.detect(
        ledger3, current3, now="2026-12-21T10:00:00Z", said=said3, names=dict(names), repo_root=repo_root
    )
    vc = discs_of(det3, ck, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert field(vc[0], "suggested_check") == (
        "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert field(claim_of(det3, ck), "current_value") == "1500"
    events3 = events2 + [as_event_dict(e) for e in field(det3, "new_events")]

    # Step 4: resolve the value_conflict; latest resolution wins
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", ck)
    resolved_vc = {
        "event_id": "evt-resolved-vc",
        "at": "2026-12-21T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "2500",
        "fingerprint": None,
    }
    events4 = events3 + [resolved_vc]
    ledger4 = fl.Ledger(runs=[r1, r2, r3], observations=[o1, o2, o3], events=list(events4))
    det4 = discrepancy_detector.detect(
        ledger4, current3, now="2026-12-21T13:00:00Z", said=said3, names=dict(names), repo_root=repo_root
    )
    assert field(claim_of(det4, ck), "current_value") == "2500"
    assert not [d for d in discs_of(det4, ck, "value_conflict") if field(d, "status") == "open"]

    # Step 5: instead, a resolution on the low_support item counts
    low_id = discrepancy_detector.discrepancy_id("low_support", ck)
    resolved_low = {
        "event_id": "evt-resolved-low",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": low_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "1200",
        "fingerprint": None,
    }
    ledger5 = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=events1 + [resolved_low])
    det5 = discrepancy_detector.detect(
        ledger5, current, now="2026-12-20T13:00:00Z", said=said, names=dict(names), repo_root=repo_root
    )
    assert field(claim_of(det5, ck), "current_value") == "1200"