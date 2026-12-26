# hotdocs-criterion: sha256:4ea92e948116889febcfe53736a1d17daec50d6c1e320511cac3c8b371d2b3cb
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _candidate_ledger_paths():
    bases = [Path(os.getcwd()) / "gen" / "fact-ledger"]
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                bases.append(p / "fact-ledger")
                break
    except Exception:
        pass
    out = []
    for base in bases:
        for path in (base / "fact_ledger.py", base / "fact_ledger" / "__init__.py"):
            if path.is_file():
                out.append(path)
    return out


def _ledger_class():
    existing = sys.modules.get("fact_ledger")
    if existing is not None and hasattr(existing, "Ledger"):
        return existing.Ledger
    for path in _candidate_ledger_paths():
        try:
            mod = load_module(str(path), "fact_ledger")
            if hasattr(mod, "Ledger"):
                return mod.Ledger
        except Exception:
            continue
    return _LocalLedger


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def observation_id(rid, fact):
    payload = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"


def make_fact(source_id, name, value):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_run(rid, source_id, content_hash, started_at=STARTED):
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + rid,
        "started_at": started_at,
    }


def make_obs(rid, source_id, message_id, name, value):
    f = make_fact(source_id, name, value)
    return {
        "observation_id": observation_id(rid, f),
        "run_id": rid,
        "claim_key": claim_key(f),
        "fact": f,
        "message_id": message_id,
    }


def alder_key():
    return claim_key(make_fact("a.eml", "Alder", "1,000"))


def brook_key():
    return claim_key(make_fact("c.eml", "Brook", "2,500"))


def v_id():
    return discrepancy_detector.discrepancy_id("value_conflict", alder_key())


def make_events(fingerprint):
    vid = v_id()
    return [
        {
            "event_id": "ev-opened",
            "at": "2026-12-20T10:05:00Z",
            "discrepancy_id": vid,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": fingerprint,
        },
        {
            "event_id": "ev-resolved",
            "at": "2026-12-20T10:10:00Z",
            "discrepancy_id": vid,
            "action": "resolved",
            "actor": "person:liam",
            "note": None,
            "value": "1,000",
            "fingerprint": fingerprint,
        },
    ]


def build(a_value="1,000", b_value="10,000", events=(), extra_a=None, e_value=None):
    runs = [
        make_run("ra", "a.eml", "ha"),
        make_run("rb", "b.eml", "hb"),
        make_run("rc", "c.eml", "hc"),
    ]
    observations = [
        make_obs("ra", "a.eml", "m1", "Alder", a_value),
        make_obs("rb", "b.eml", "m2", "Alder", b_value),
        make_obs("rc", "c.eml", "m3", "Brook", "2,500"),
        make_obs("rc", "c.eml", "m4", "Brook", "2500"),
    ]
    if extra_a is not None:
        observations.append(make_obs("ra", "a.eml", "m1", "Alder", extra_a))
    current = {"a.eml": "ha", "b.eml": "hb", "c.eml": "hc"}
    said = {
        "a.eml": {"m1": ["2026-01-05T09:00:00Z", "time", "ann"]},
        "b.eml": {"m2": ["2026-01-07T09:00:00Z", "time", "bo"]},
        "c.eml": {
            "m3": ["2026-01-08T09:00:00Z", "time", "cy"],
            "m4": ["2026-01-09T09:00:00Z", "time", "di"],
        },
    }
    oe = None
    if e_value is not None:
        runs.append(make_run("re", "e.eml", "he", "2026-12-20T10:30:00Z"))
        oe = make_obs("re", "e.eml", "m5", "Alder", e_value)
        observations.append(oe)
        current["e.eml"] = "he"
        said["e.eml"] = {"m5": ["2026-02-01T09:00:00Z", "time", "eve"]}
    Ledger = _ledger_class()
    ledger = Ledger(runs=runs, observations=observations, events=list(events))
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said)
    return det, oe


def claim(det, key):
    found = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1
    return found[0]


def claim_values(det, key):
    return [field(v, "value") for v in field(det, "values") if field(v, "claim_key") == key]


def disc_by_id(det, did):
    return [d for d in field(det, "discrepancies") if field(d, "discrepancy_id") == did]


def events_for(det, did):
    return [e for e in field(det, "new_events") if field(e, "discrepancy_id") == did]


def test_grouped_numbers_compare_as_one_value():
    det, _ = build()
    alder = claim(det, alder_key())
    assert claim_values(det, alder_key()) == ["1000", "10000"]
    assert field(alder, "current_value") == "10000"
    vs = disc_by_id(det, v_id())
    assert len(vs) == 1
    v = vs[0]
    assert field(v, "kind") == "value_conflict"
    assert field(v, "status") == "open"
    assert list(field(v, "values")) == ["1000", "10000"]

    claim(det, brook_key())
    assert claim_values(det, brook_key()) == ["2500"]
    assert not [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == brook_key() and field(d, "kind") == "value_conflict"
    ]


def test_saved_resolution_with_grouped_fingerprint_stays_resolved():
    det, _ = build(events=make_events("1,000|10,000"))
    vs = disc_by_id(det, v_id())
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(det, v_id()) == []
    assert field(claim(det, alder_key()), "current_value") == "1,000"


def test_saved_fingerprint_in_other_order_matches():
    det, _ = build(events=make_events("10,000|1,000"))
    vs = disc_by_id(det, v_id())
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(det, v_id()) == []


def test_changed_fingerprint_reopens():
    det, _ = build(events=make_events("1,000|12,000"))
    evs = events_for(det, v_id())
    assert len(evs) == 1
    assert field(evs[0], "action") == "reopened"


def test_fingerprint_with_merged_values_matches():
    det, _ = build(a_value="1000", b_value="5000", events=make_events("1,000|1000|5000"), extra_a="1,000")
    vs = disc_by_id(det, v_id())
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(det, v_id()) == []


def test_conflict_resolved_only_by_spelling_goes_quietly():
    det, _ = build(b_value="1000", events=make_events("1,000|1000"))
    assert disc_by_id(det, v_id()) == []
    assert events_for(det, v_id()) == []
    assert field(claim(det, alder_key()), "current_value") == "1,000"


def test_value_holding_pipe_still_matches_when_unchanged():
    det, _ = build(a_value="a|b", b_value="c", events=make_events("a|b|c"))
    vs = disc_by_id(det, v_id())
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(det, v_id()) == []


def test_newer_statement_of_resolved_value_written_differently_does_not_reopen():
    det, _ = build(events=make_events("1,000|10,000"), e_value="1000")
    evs = [e for e in events_for(det, v_id()) if field(e, "action") == "reopened"]
    assert evs == []


def test_newer_statement_of_other_value_reopens_with_after_fingerprint():
    det, oe = build(events=make_events("1,000|10,000"), e_value="1,200")
    evs = [e for e in events_for(det, v_id()) if field(e, "action") == "reopened"]
    assert len(evs) == 1
    fp = field(evs[0], "fingerprint")
    assert fp.endswith("|after " + oe["observation_id"])