# hotdocs-criterion: sha256:f2e53e14f6d21854a9f1005baf314f5c16f2817e090c1ceeccdc750a0acc373d
import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import discrepancy_detector


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    out = []
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                out.append(p)
                break
    except Exception:
        pass
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        out.append(cwd_gen)
    return out


def _find_fact_ledger_path():
    for gen in _candidate_gen_dirs():
        base = gen / "fact-ledger"
        if (base / "fact_ledger.py").is_file():
            return base / "fact_ledger.py"
        if (base / "fact_ledger" / "__init__.py").is_file():
            return base / "fact_ledger" / "__init__.py"
    return None


_FL_CACHE = []


def _fact_ledger():
    if _FL_CACHE:
        return _FL_CACHE[0]
    module = None
    path = _find_fact_ledger_path()
    if path is not None:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    module = existing
            except OSError:
                pass
        if module is None:
            try:
                module = load_module(str(path), "fact_ledger")
            except Exception:
                module = None
    _FL_CACHE.append(module)
    return module


@dataclasses.dataclass
class _LocalLedger:
    runs: list
    observations: list
    events: list


def make_ledger(runs, observations, events):
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        return fl.Ledger(runs=runs, observations=observations, events=events)
    return _LocalLedger(runs=runs, observations=observations, events=events)


# Local implementations exactly as the fact-ledger interface documents them.
def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_run(source_id, content_hash, started_at=STARTED, digest=None):
    digest = digest or ("digest-" + source_id)
    rid = run_id(source_id, content_hash, "m", "p", 1, digest)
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


def make_obs(run, message_id, entity_name, value):
    fact = {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": entity_name,
        "attribute": "value",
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
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def key_of(entity_name):
    return claim_key({"kind": "attribute", "entity_type": "contract",
                      "entity_name": entity_name, "attribute": "value"})


ALDER = key_of("Alder")
BROOK = key_of("Brook")


def v_id():
    return discrepancy_detector.discrepancy_id("value_conflict", ALDER)


def base_said():
    return {
        "a.eml": {"m1": ["2026-01-05T09:00:00Z", "time", "ann"]},
        "b.eml": {"m2": ["2026-01-07T09:00:00Z", "time", "bo"]},
        "c.eml": {"m3": ["2026-01-08T09:00:00Z", "time", "cy"],
                  "m4": ["2026-01-09T09:00:00Z", "time", "di"]},
    }


def base_current():
    return {"a.eml": "ha", "b.eml": "hb", "c.eml": "hc"}


def build(a_value="1,000", b_value="10,000"):
    ra = make_run("a.eml", "ha")
    rb = make_run("b.eml", "hb")
    rc = make_run("c.eml", "hc")
    oa = make_obs(ra, "m1", "Alder", a_value)
    ob = make_obs(rb, "m2", "Alder", b_value)
    oc = make_obs(rc, "m3", "Brook", "2,500")
    od = make_obs(rc, "m4", "Brook", "2500")
    return [ra, rb, rc], [oa, ob, oc, od], ra


def events_with(fingerprint):
    vid = v_id()
    return [
        {"event_id": "e000000000000001", "at": "2026-12-20T10:05:00Z", "discrepancy_id": vid,
         "action": "opened", "actor": "rule:detector", "note": None, "value": None,
         "fingerprint": "1,000|10,000"},
        {"event_id": "e000000000000002", "at": "2026-12-20T10:10:00Z", "discrepancy_id": vid,
         "action": "resolved", "actor": "person:liam", "note": None, "value": "1,000",
         "fingerprint": fingerprint},
    ]


def run_detect(runs, observations, events, current=None, said=None):
    ledger = make_ledger(runs, observations, events)
    return discrepancy_detector.detect(
        ledger,
        current if current is not None else base_current(),
        now=NOW,
        said=said if said is not None else base_said(),
    )


def claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1
    return found[0]


def claim_values(detection, key):
    return [field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == key]


def discs(detection, kind=None, did=None, key=None):
    out = []
    for d in field(detection, "discrepancies"):
        if kind is not None and field(d, "kind") != kind:
            continue
        if did is not None and field(d, "discrepancy_id") != did:
            continue
        if key is not None and field(d, "claim_key") != key:
            continue
        out.append(d)
    return out


def v_events(detection, action=None):
    vid = v_id()
    return [e for e in field(detection, "new_events")
            if field(e, "discrepancy_id") == vid and (action is None or field(e, "action") == action)]


def test_no_events_conflict_and_grouped_numbers():
    runs, obs, _ = build()
    det = run_detect(runs, obs, [])
    assert claim_values(det, ALDER) == ["1000", "10000"]
    assert field(claim(det, ALDER), "current_value") == "10000"
    v = discs(det, kind="value_conflict", key=ALDER)
    assert len(v) == 1
    assert field(v[0], "discrepancy_id") == v_id()
    assert field(v[0], "status") == "open"
    assert field(v[0], "values") == ["1000", "10000"]
    assert claim_values(det, BROOK) == ["2500"]
    assert discs(det, kind="value_conflict", key=BROOK) == []


def test_saved_resolution_with_separators_holds():
    runs, obs, _ = build()
    det = run_detect(runs, obs, events_with("1,000|10,000"))
    v = discs(det, did=v_id())
    assert len(v) == 1
    assert field(v[0], "status") == "resolved"
    assert v_events(det) == []
    assert field(claim(det, ALDER), "current_value") == "1,000"


def test_saved_fingerprint_other_order_holds():
    runs, obs, _ = build()
    det = run_detect(runs, obs, events_with("10,000|1,000"))
    v = discs(det, did=v_id())
    assert len(v) == 1
    assert field(v[0], "status") == "resolved"
    assert v_events(det) == []


def test_saved_fingerprint_different_values_reopens():
    runs, obs, _ = build()
    det = run_detect(runs, obs, events_with("1,000|12,000"))
    assert len(v_events(det, "reopened")) == 1


def test_saved_fingerprint_with_duplicate_spellings_holds():
    runs, obs, ra = build(a_value="1000", b_value="5000")
    extra = make_obs(ra, "m1", "Alder", "1,000")
    det = run_detect(runs, obs + [extra], events_with("1,000|1000|5000"))
    v = discs(det, did=v_id())
    assert len(v) == 1
    assert field(v[0], "status") == "resolved"
    assert v_events(det) == []


def test_conflict_only_from_spelling_is_gone():
    runs, obs, _ = build(a_value="1,000", b_value="1000")
    det = run_detect(runs, obs, events_with("1,000|1000"))
    assert discs(det, did=v_id()) == []
    assert v_events(det) == []
    assert field(claim(det, ALDER), "current_value") == "1,000"


def test_values_containing_bar_match_literally():
    runs, obs, _ = build(a_value="a|b", b_value="c")
    det = run_detect(runs, obs, events_with("a|b|c"))
    v = discs(det, did=v_id())
    assert len(v) == 1
    assert field(v[0], "status") == "resolved"
    assert v_events(det) == []


def _with_e(e_value):
    runs, obs, _ = build()
    re_run = make_run("e.eml", "he", started_at="2026-12-20T10:30:00Z")
    oe = make_obs(re_run, "m5", "Alder", e_value)
    said = base_said()
    said["e.eml"] = {"m5": ["2026-02-01T09:00:00Z", "time", "eve"]}
    current = base_current()
    current["e.eml"] = "he"
    det = run_detect(runs + [re_run], obs + [oe], events_with("1,000|10,000"),
                     current=current, said=said)
    return det, oe


def test_newer_statement_of_resolved_value_other_spelling_does_not_reopen():
    det, _ = _with_e("1000")
    assert v_events(det, "reopened") == []


def test_newer_statement_of_other_value_reopens():
    det, oe = _with_e("1,200")
    reopened = v_events(det, "reopened")
    assert len(reopened) == 1
    assert field(reopened[0], "fingerprint").endswith("|after " + oe["observation_id"])