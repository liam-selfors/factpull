# hotdocs-criterion: sha256:835c8b0f03fd61c9c8a52b64152b7105a84e33384c3d1a2750c5800a3d3a03e3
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


# ---------------------------------------------------------------- helpers per fact-ledger spec


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                     _normalize(fact["attribute"])])


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


_CTX = {}


def _context():
    if _CTX:
        return _CTX
    candidates = [Path(os.getcwd())]
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p.parent)
    except (TypeError, AttributeError):
        pass
    repo_root = None
    ledger_mod = None
    for root in candidates:
        base = root / "gen" / "fact-ledger"
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        repo_root = str(root)
        existing = sys.modules.get("fact_ledger")
        try:
            if existing is not None and getattr(existing, "__file__", None) and \
                    Path(existing.__file__).resolve() == path.resolve():
                ledger_mod = existing
            else:
                ledger_mod = load_module(str(path), "fact_ledger")
        except Exception:
            ledger_mod = None
        break
    _CTX["repo_root"] = repo_root
    _CTX["ledger_cls"] = getattr(ledger_mod, "Ledger", None) or _FallbackLedger
    return _CTX


EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def event_dict(ev):
    out = {}
    for k in EVENT_KEYS:
        try:
            out[k] = field(ev, k)
        except (KeyError, AttributeError):
            out[k] = None
    return out


def make_run(source_id, content_hash, started_at):
    rid = _run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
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


def make_ledger(runs, observations, events):
    cls = _context()["ledger_cls"]
    return cls(runs=list(runs), observations=list(observations), events=list(events))


def r1():
    return make_run("a", "ha", "2026-12-20T10:00:00Z")


def r2():
    return make_run("b", "hb", "2026-12-20T10:00:00Z")


def r3():
    return make_run("c", "hc", "2026-12-21T09:00:00Z")


def o1():
    return make_obs(r1(), "a1", "1000")


def o2():
    return make_obs(r2(), "b1", "2000")


def ck():
    return o1()["claim_key"]


def vc_id():
    return discrepancy_detector.discrepancy_id("value_conflict", ck())


def claim_ids():
    kinds = ("unstable", "value_conflict", "superseded", "low_support", "dropped")
    return {discrepancy_detector.discrepancy_id(k, ck()) for k in kinds}


def s1():
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    }


def s2():
    s = s1()
    s["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    return s


CUR_AB = {"a": "ha", "b": "hb"}
CUR_ABC = {"a": "ha", "b": "hb", "c": "hc"}


def run_detect(ledger, current, now, said):
    root = _context()["repo_root"]
    if root is None:
        return discrepancy_detector.detect(ledger, dict(current), now=now, said=said)
    return discrepancy_detector.detect(ledger, dict(current), now=now, said=said, repo_root=root)


def claim_of(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == ck()]
    assert len(matches) == 1
    return matches[0]


def discs_of(det, kind=None):
    out = [d for d in field(det, "discrepancies") if field(d, "claim_key") == ck()]
    if kind is not None:
        out = [d for d in out if field(d, "kind") == kind]
    return out


def events_for(det, actions, ids=None):
    ids = ids if ids is not None else {vc_id()}
    return [e for e in field(det, "new_events")
            if field(e, "discrepancy_id") in ids and field(e, "action") in actions]


def base_events():
    det = run_detect(make_ledger([r1(), r2()], [o1(), o2()], []), CUR_AB, "2026-12-20T11:00:00Z", s1())
    opened = events_for(det, ("opened",))
    assert len(opened) == 1
    resolved = {
        "event_id": "resolved-1",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": vc_id(),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "1000",
        "fingerprint": "1000|2000",
    }
    return [event_dict(opened[0]), resolved]


def test_initial_value_conflict_opened():
    det = run_detect(make_ledger([r1(), r2()], [o1(), o2()], []), CUR_AB, "2026-12-20T11:00:00Z", s1())
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "discrepancy_id") == vc_id()
    opened = events_for(det, ("opened",))
    assert len(opened) == 1
    assert field(opened[0], "fingerprint") == "1000|2000"


def test_resolved_holds():
    events = base_events()
    det = run_detect(make_ledger([r1(), r2()], [o1(), o2()], events), CUR_AB, "2026-12-20T13:00:00Z", s1())
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "resolved"
    assert field(claim_of(det), "current_value") == "1000"
    assert list(field(det, "new_events")) == []


def test_newer_statement_reopens():
    events = base_events()
    o3 = make_obs(r3(), "c1", "2500")
    det = run_detect(make_ledger([r1(), r2(), r3()], [o1(), o2(), o3], events),
                     CUR_ABC, "2026-12-21T10:00:00Z", s2())
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    reopened = events_for(det, ("reopened",))
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500|after " + o3["observation_id"]
    assert field(claim_of(det), "current_value") == "1000"
    assert field(vcs[0], "suggested_check") == (
        "You resolved this to 1000 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert discs_of(det, "superseded") == []


def test_newer_statement_agreeing_does_not_reopen():
    events = base_events()
    o3 = make_obs(r3(), "c1", "1000")
    det = run_detect(make_ledger([r1(), r2(), r3()], [o1(), o2(), o3], events),
                     CUR_ABC, "2026-12-21T10:00:00Z", s2())
    open_vcs = [d for d in discs_of(det, "value_conflict") if field(d, "status") == "open"]
    assert open_vcs == []
    assert events_for(det, ("reopened",), claim_ids()) == []
    assert field(claim_of(det), "current_value") == "1000"


def test_undated_new_value_reopens_on_values_only():
    events = base_events()
    o3 = make_obs(r3(), "c1", "2500")
    det = run_detect(make_ledger([r1(), r2(), r3()], [o1(), o2(), o3], events),
                     CUR_ABC, "2026-12-21T10:00:00Z", s1())
    reopened = events_for(det, ("reopened",))
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint") == "1000|2000|2500"
    assert field(claim_of(det), "current_value") == "1000"
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1
    check = field(vcs[0], "suggested_check")
    assert check.startswith("Values differ: 1000 / 2000 / 2500.")
    assert check.endswith("(c has no date)")


def test_second_resolution_to_newest_value_settles():
    events = base_events()
    o3 = make_obs(r3(), "c1", "2500")
    runs = [r1(), r2(), r3()]
    obs = [o1(), o2(), o3]
    det = run_detect(make_ledger(runs, obs, events), CUR_ABC, "2026-12-21T10:00:00Z", s2())
    reopened = events_for(det, ("reopened",))
    assert len(reopened) == 1
    resolved2 = {
        "event_id": "resolved-2",
        "at": "2026-12-21T12:00:00Z",
        "discrepancy_id": vc_id(),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2500",
        "fingerprint": "1000|2000|2500|after " + o3["observation_id"],
    }
    events2 = events + [event_dict(reopened[0]), resolved2]
    det2 = run_detect(make_ledger(runs, obs, events2), CUR_ABC, "2026-12-21T13:00:00Z", s2())
    assert discs_of(det2, "value_conflict") == []
    assert events_for(det2, ("opened", "reopened"), claim_ids()) == []
    assert field(claim_of(det2), "current_value") == "2500"