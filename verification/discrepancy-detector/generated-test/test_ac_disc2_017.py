# hotdocs-criterion: sha256:1ed8555e3850bde89eb2dfd8c797950917821fdd55cf333f3583375f12cebd91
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
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


_LEDGER_CLS = []


def _ledger_cls():
    if _LEDGER_CLS:
        return _LEDGER_CLS[0]
    cls = None
    candidates = []
    for root in (Path(os.getcwd()), _find_gen().parent if _find_gen() is not None else None):
        if root is None:
            continue
        base = root / "gen" / "fact-ledger"
        candidates.append(base / "fact_ledger.py")
        candidates.append(base / "fact_ledger" / "__init__.py")
    for path in candidates:
        try:
            if not path.is_file():
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None) and \
                    os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                mod = existing
            else:
                mod = load_module(str(path), "fact_ledger")
            cls = getattr(mod, "Ledger", None)
            if cls is not None:
                break
        except Exception:
            cls = None
    if cls is None:
        cls = _LocalLedger
    _LEDGER_CLS.append(cls)
    return cls


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join([
        "attribute",
        fact["entity_type"],
        normalize(fact["entity_name"]),
        normalize(fact["attribute"]),
    ])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _h16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


MODEL = "m"
PROMPT = "p"


def make_run(source_id, content_hash, started_at, digest):
    rid = run_id(source_id, content_hash, MODEL, PROMPT, 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PROMPT,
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
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_obs(run, message_id, value):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def to_event_dict(ev):
    return {k: field(ev, k) for k in EVENT_KEYS}


def make_ledger(runs, observations, events):
    cls = _ledger_cls()
    return cls(runs=list(runs), observations=list(observations), events=list(events))


R1 = make_run("a", "ha", "2026-12-20T10:00:00Z", "da")
R2 = make_run("b", "hb", "2026-12-20T10:00:00Z", "db")
R3 = make_run("c", "hc", "2026-12-21T09:00:00Z", "dc")
O1 = make_obs(R1, "a1", "1000")
O2 = make_obs(R2, "b1", "2000")
CLAIM = O1["claim_key"]

CURRENT1 = {"a": "ha", "b": "hb"}
CURRENT2 = {"a": "ha", "b": "hb", "c": "hc"}
S1 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time"]},
}
S2 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time"]},
    "c": {"c1": ["2024-05-01T10:00:00Z", "time"]},
}


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CLAIM)


def detect(ledger, current, now, said):
    gen = _find_gen()
    if gen is not None:
        return discrepancy_detector.detect(ledger, current, now=now, said=said, repo_root=str(gen.parent))
    return discrepancy_detector.detect(ledger, current, now=now, said=said)


def claim_of(det):
    found = [c for c in field(det, "claims") if field(c, "claim_key") == CLAIM]
    assert len(found) == 1, found
    return found[0]


def discs_of(det, kind):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == CLAIM and field(d, "kind") == kind
    ]


def events_for(det, action):
    vid = vc_id()
    return [
        e for e in field(det, "new_events")
        if field(e, "discrepancy_id") == vid and field(e, "action") == action
    ]


def resolved_ledger_events():
    det = detect(make_ledger([R1, R2], [O1, O2], []), CURRENT1, "2026-12-20T11:00:00Z", S1)
    opened = events_for(det, "opened")
    assert len(opened) == 1
    resolved = {
        "event_id": "resolved-event-1",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": vc_id(),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "1000",
        "fingerprint": "1000|2000",
    }
    return [to_event_dict(opened[0]), resolved]


def test_step1_value_conflict_opened():
    det = detect(make_ledger([R1, R2], [O1, O2], []), CURRENT1, "2026-12-20T11:00:00Z", S1)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    vc = vcs[0]
    assert field(vc, "discrepancy_id") == vc_id()
    assert field(vc, "status") == "open"
    opened = events_for(det, "opened")
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"


def test_step2_resolved():
    events = resolved_ledger_events()
    det = detect(make_ledger([R1, R2], [O1, O2], events), CURRENT1, "2026-12-20T13:00:00Z", S1)
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []


def _reopen_by_newer_statement():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "2500")
    det = detect(
        make_ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT2, "2026-12-21T10:00:00Z", S2
    )
    return events, o3, det


def test_step3_reopened_by_newer_statement():
    _, o3, det = _reopen_by_newer_statement()
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    vc = vcs[0]
    assert field(vc, "status") == "open"
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500|after " + o3["observation_id"]
    assert field(claim_of(det), "current_value") == "1000"
    assert field(vc, "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert discs_of(det, "superseded") == []


def test_step4_agreeing_newer_statement():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "1000")
    det = detect(
        make_ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT2, "2026-12-21T10:00:00Z", S2
    )
    open_vcs = [d for d in discs_of(det, "value_conflict") if field(d, "status") == "open"]
    assert open_vcs == []
    assert events_for(det, "reopened") == []
    assert field(claim_of(det), "current_value") == "1000"


def test_step5_undated_newer_run_reopens_by_values_only():
    events = resolved_ledger_events()
    o3 = make_obs(R3, "c1", "2500")
    det = detect(
        make_ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT2, "2026-12-21T10:00:00Z", S1
    )
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    check = field(vcs[0], "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")


def test_step6_second_resolution_to_newest_value():
    events, o3, det = _reopen_by_newer_statement()
    reopened = events_for(det, "reopened")
    assert len(reopened) == 1
    resolved2 = {
        "event_id": "resolved-event-2",
        "at": "2026-12-21T12:00:00Z",
        "discrepancy_id": vc_id(),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2500",
        "fingerprint": "1000|2000|2500|after " + o3["observation_id"],
    }
    events2 = list(events) + [to_event_dict(reopened[0]), resolved2]
    det2 = detect(
        make_ledger([R1, R2, R3], [O1, O2, o3], events2), CURRENT2, "2026-12-21T13:00:00Z", S2
    )
    assert discs_of(det2, "value_conflict") == []
    assert events_for(det2, "opened") == []
    assert events_for(det2, "reopened") == []
    assert field(claim_of(det2), "current_value") == "2500"