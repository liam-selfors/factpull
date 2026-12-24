# hotdocs-criterion: sha256:ea5f35a0bf5ae312dfdf95f12418209a6d63b8cd59b9d1090a52ee61d956892e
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


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


# --- local implementations of fact-ledger's documented key functions ---

def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            base = p / "fact-ledger"
            path = base / "fact_ledger.py"
            if not path.is_file():
                path = base / "fact_ledger" / "__init__.py"
            if not path.is_file():
                return None
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing
                except OSError:
                    pass
            try:
                return load_module(str(path), "fact_ledger")
            except Exception:
                return None
    return None


class Ctx:
    def __init__(self, repo_root):
        self.repo_root = repo_root
        fl = _find_fact_ledger()
        self.ledger_cls = getattr(fl, "Ledger", None) if fl is not None else None
        if self.ledger_cls is None:
            self.ledger_cls = _LocalLedger

    def ledger(self, runs, observations, events):
        return self.ledger_cls(runs=list(runs), observations=list(observations), events=list(events))

    def detect(self, led, current, now, said):
        return discrepancy_detector.detect(led, current, now=now, said=said, repo_root=self.repo_root)


def make_run(source_id, content_hash, started_at):
    digest = "digest-" + source_id
    rid = _run_id(source_id, content_hash, "m", "p", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_obs(run, message_id, value):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def event_dict(ev):
    return {name: field(ev, name) for name in EVENT_FIELDS}


def test_ac_disc2_017(tmp_path):
    ctx = Ctx(str(tmp_path))

    r1 = make_run("a", "ha", "2026-12-20T10:00:00Z")
    r2 = make_run("b", "hb", "2026-12-20T10:00:00Z")
    r3 = make_run("c", "hc", "2026-12-21T09:00:00Z")
    o1 = make_obs(r1, "a1", "1000")
    o2 = make_obs(r2, "b1", "2000")
    ck = o1["claim_key"]
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", ck)

    s1 = {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
        "b": {"b1": ["2024-03-04T10:00:00Z", "time"]},
    }
    s2 = {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
        "b": {"b1": ["2024-03-04T10:00:00Z", "time"]},
        "c": {"c1": ["2024-05-01T10:00:00Z", "time"]},
    }
    cur2 = {"a": "ha", "b": "hb"}
    cur3 = {"a": "ha", "b": "hb", "c": "hc"}

    def claim_of(det):
        claims = [c for c in field(det, "claims") if field(c, "claim_key") == ck]
        assert len(claims) == 1
        return claims[0]

    def discs_of(det, kind=None):
        return [
            d for d in field(det, "discrepancies")
            if field(d, "claim_key") == ck and (kind is None or field(d, "kind") == kind)
        ]

    def events_for(det, did, action=None):
        return [
            e for e in field(det, "new_events")
            if field(e, "discrepancy_id") == did and (action is None or field(e, "action") == action)
        ]

    def resolved_event(value, fingerprint, at, eid):
        return {
            "event_id": eid,
            "at": at,
            "discrepancy_id": vc_id,
            "action": "resolved",
            "actor": "person:reviewer",
            "note": None,
            "value": value,
            "fingerprint": fingerprint,
        }

    # Step 1: open conflict.
    det = ctx.detect(ctx.ledger([r1, r2], [o1, o2], []), cur2, "2026-12-20T11:00:00Z", s1)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert list(field(vcs[0], "values")) == ["1000", "2000"]
    opened = events_for(det, vc_id, "opened")
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"
    events = [
        event_dict(opened[0]),
        resolved_event("1000", "1000|2000", "2026-12-20T12:00:00Z", "res0000000000001"),
    ]

    # Step 2: resolved stands.
    det = ctx.detect(ctx.ledger([r1, r2], [o1, o2], events), cur2, "2026-12-20T13:00:00Z", s1)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []

    # Step 3: newer statement reopens.
    o3 = make_obs(r3, "c1", "2500")
    led3 = ctx.ledger([r1, r2, r3], [o1, o2, o3], events)
    det = ctx.detect(led3, cur3, "2026-12-21T10:00:00Z", s2)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    vc = vcs[0]
    assert field(vc, "status") == "open"
    reopened = events_for(det, vc_id, "reopened")
    assert len(reopened) == 1
    assert len(events_for(det, vc_id)) == 1
    fp = "1000|2000|2500|after " + o3["observation_id"]
    assert field(reopened[0], "fingerprint") == fp
    assert field(claim_of(det), "current_value") == "1000"
    assert field(vc, "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert discs_of(det, "superseded") == []
    reopened_ev = event_dict(reopened[0])

    # Step 4: o3 agrees with resolution.
    o3_same = make_obs(r3, "c1", "1000")
    det = ctx.detect(ctx.ledger([r1, r2, r3], [o1, o2, o3_same], events), cur3, "2026-12-21T10:00:00Z", s2)
    assert [d for d in discs_of(det, "value_conflict") if field(d, "status") == "open"] == []
    assert [e for e in field(det, "new_events") if field(e, "action") == "reopened"] == []
    assert field(claim_of(det), "current_value") == "1000"

    # Step 5: o3 undated.
    det = ctx.detect(led3, cur3, "2026-12-21T10:00:00Z", s1)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    reopened_u = events_for(det, vc_id, "reopened")
    assert len(reopened_u) == 1
    assert field(reopened_u[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    check = field(vcs[0], "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")

    # Step 6: second resolution to the newest value.
    events6 = events + [
        reopened_ev,
        resolved_event("2500", fp, "2026-12-21T12:00:00Z", "res0000000000002"),
    ]
    det = ctx.detect(ctx.ledger([r1, r2, r3], [o1, o2, o3], events6), cur3, "2026-12-21T13:00:00Z", s2)
    assert discs_of(det, "value_conflict") == []
    claim_ids = {discrepancy_detector.discrepancy_id(k, ck) for k in discrepancy_detector.KINDS}
    bad = [
        e for e in field(det, "new_events")
        if field(e, "discrepancy_id") in claim_ids and field(e, "action") in ("opened", "reopened")
    ]
    assert bad == []
    assert field(claim_of(det), "current_value") == "2500"