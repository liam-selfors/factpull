# hotdocs-criterion: sha256:332b5c4118608ee4219c3b30a69fe9abecb7fdb2b0e619087e0961eb1c77f19e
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


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


_FL_CACHE = {}


def _fact_ledger():
    if "m" in _FL_CACHE:
        return _FL_CACHE["m"]
    module = None
    candidates = []
    cwd_base = Path.cwd() / "gen" / "fact-ledger"
    candidates.append(cwd_base)
    gen = _gen_dir()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    module = existing
                    break
            except OSError:
                pass
        try:
            module = load_module(str(path), "fact_ledger")
            break
        except Exception:
            module = None
    _FL_CACHE["m"] = module
    return module


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def _run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest]))


def _observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                     _normalize(fact["attribute"])])


MODEL = "m"
PROMPT = "p"


def make_run(source_id, content_hash, started_at):
    digest = "d-" + source_id
    rid = _run_id(source_id, content_hash, MODEL, PROMPT, 1, digest)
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


def make_obs(run, message_id, value):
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
        "evidence": {
            "source_id": run["source_id"],
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


R1 = make_run("a", "ha", "2026-12-20T10:00:00Z")
R2 = make_run("b", "hb", "2026-12-20T10:00:00Z")
R3 = make_run("c", "hc", "2026-12-21T09:00:00Z")
O1 = make_obs(R1, "a1", "1000")
O2 = make_obs(R2, "b1", "2000")
CK = O1["claim_key"]

CURRENT_AB = {"a": "ha", "b": "hb"}
CURRENT_ABC = {"a": "ha", "b": "hb", "c": "hc"}

S1 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
}
S2 = {
    "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "c": {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]},
}

EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", CK)


def as_event_dict(ev):
    return {k: field(ev, k) for k in EVENT_KEYS}


def ledger(runs, observations, events):
    fl = _fact_ledger()
    cls = getattr(fl, "Ledger", None) if fl is not None else None
    if cls is None:
        cls = _LocalLedger
    return cls(runs=list(runs), observations=list(observations), events=list(events))


def run_detect(led, current, now, said):
    return discrepancy_detector.detect(led, current, now=now, said=said)


def claim_of(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == CK]
    assert len(matches) == 1
    return matches[0]


def vcs_of(det):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CK
    ]


def events_for(det, did):
    return [e for e in field(det, "new_events") if field(e, "discrepancy_id") == did]


def resolved_event(value, fingerprint, at, event_id):
    return {
        "event_id": event_id,
        "at": at,
        "discrepancy_id": vc_id(),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def first_resolution_events():
    det = run_detect(ledger([R1, R2], [O1, O2], []), CURRENT_AB, "2026-12-20T11:00:00Z", S1)
    opened = [e for e in events_for(det, vc_id()) if field(e, "action") == "opened"]
    assert len(opened) == 1
    return [
        as_event_dict(opened[0]),
        resolved_event("1000", "1000|2000", "2026-12-20T12:00:00Z", "e0000000000000r1"),
    ]


def test_opened_value_conflict():
    det = run_detect(ledger([R1, R2], [O1, O2], []), CURRENT_AB, "2026-12-20T11:00:00Z", S1)
    vcs = vcs_of(det)
    assert len(vcs) == 1
    d = vcs[0]
    assert field(d, "status") == "open"
    assert field(d, "discrepancy_id") == vc_id()
    opened = [e for e in events_for(det, vc_id()) if field(e, "action") == "opened"]
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"


def test_resolved_stays_resolved():
    events = first_resolution_events()
    det = run_detect(ledger([R1, R2], [O1, O2], events), CURRENT_AB, "2026-12-20T13:00:00Z", S1)
    vcs = vcs_of(det)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []


def test_reopened_by_newer_statement():
    events = first_resolution_events()
    o3 = make_obs(R3, "c1", "2500")
    det = run_detect(
        ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT_ABC, "2026-12-21T10:00:00Z", S2
    )
    vcs = vcs_of(det)
    assert len(vcs) == 1
    d = vcs[0]
    assert field(d, "status") == "open"
    reopened = [e for e in events_for(det, vc_id()) if field(e, "action") == "reopened"]
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500|after " + o3["observation_id"]
    claim = claim_of(det)
    assert field(claim, "current_value") == "1000"
    assert field(d, "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    sup = [
        x for x in field(det, "discrepancies")
        if field(x, "kind") == "superseded" and field(x, "claim_key") == CK
    ]
    assert sup == []


def test_newer_statement_agreeing_with_resolution():
    events = first_resolution_events()
    o3 = make_obs(R3, "c1", "1000")
    det = run_detect(
        ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT_ABC, "2026-12-21T10:00:00Z", S2
    )
    assert [d for d in vcs_of(det) if field(d, "status") == "open"] == []
    reopened = [e for e in events_for(det, vc_id()) if field(e, "action") == "reopened"]
    assert reopened == []
    assert field(claim_of(det), "current_value") == "1000"


def test_undated_new_value_reopens_by_values_only():
    events = first_resolution_events()
    o3 = make_obs(R3, "c1", "2500")
    det = run_detect(
        ledger([R1, R2, R3], [O1, O2, o3], events), CURRENT_ABC, "2026-12-21T10:00:00Z", S1
    )
    vcs = vcs_of(det)
    assert len(vcs) == 1
    d = vcs[0]
    reopened = [e for e in events_for(det, vc_id()) if field(e, "action") == "reopened"]
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    check = field(d, "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")


def test_second_resolution_to_newer_value():
    events = first_resolution_events()
    o3 = make_obs(R3, "c1", "2500")
    runs = [R1, R2, R3]
    obs = [O1, O2, o3]
    det = run_detect(ledger(runs, obs, events), CURRENT_ABC, "2026-12-21T10:00:00Z", S2)
    reopened = [e for e in events_for(det, vc_id()) if field(e, "action") == "reopened"]
    assert len(reopened) == 1
    fp = "1000|2000|2500|after " + o3["observation_id"]
    events2 = events + [
        as_event_dict(reopened[0]),
        resolved_event("2500", fp, "2026-12-21T12:00:00Z", "e0000000000000r2"),
    ]
    det2 = run_detect(ledger(runs, obs, events2), CURRENT_ABC, "2026-12-21T13:00:00Z", S2)
    assert vcs_of(det2) == []
    bad = [
        e for e in events_for(det2, vc_id()) if field(e, "action") in ("opened", "reopened")
    ]
    assert bad == []
    assert field(claim_of(det2), "current_value") == "2500"