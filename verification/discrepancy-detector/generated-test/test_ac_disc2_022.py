# hotdocs-criterion: sha256:8ae55948cdcf0fb470a2fde3ab500919c9beb75bfea652b2150991df75df9254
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
class _FallbackLedger:
    runs: list
    observations: list
    events: list


_LEDGER_CLASS = []


def _candidate_ledger_paths():
    paths = []
    bases = [Path(os.getcwd()) / "gen" / "fact-ledger"]
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                bases.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in bases:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        if flat.is_file():
            paths.append(flat)
        elif pkg.is_file():
            paths.append(pkg)
    return paths


def ledger_class():
    if _LEDGER_CLASS:
        return _LEDGER_CLASS[0]
    cls = None
    for path in _candidate_ledger_paths():
        try:
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None) and \
                    Path(existing.__file__).resolve() == path.resolve():
                mod = existing
            else:
                mod = load_module(str(path), "fact_ledger")
            cls = getattr(mod, "Ledger", None)
            if cls is not None:
                break
        except Exception:
            cls = None
    if cls is None:
        cls = _FallbackLedger
    _LEDGER_CLASS.append(cls)
    return cls


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                     normalize(fact["attribute"])])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


MODEL = "m"
PROMPT = "p"
STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def make_run(source_id, content_hash, started_at=STARTED):
    rid = run_id(source_id, content_hash, MODEL, PROMPT, 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": MODEL,
        "prompt_version": PROMPT,
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": started_at,
    }


def make_fact(source_id, entity_name, value):
    return {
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
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_obs(run, entity_name, value, message_id):
    fact = make_fact(run["source_id"], entity_name, value)
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


ALDER_KEY = "attribute|contract|alder|value"
BROOK_KEY = "attribute|contract|brook|value"


def v_id():
    return discrepancy_detector.discrepancy_id("value_conflict", ALDER_KEY)


def make_events(fingerprint):
    V = v_id()
    return [
        {
            "event_id": "e-opened",
            "at": "2026-12-20T10:05:00Z",
            "discrepancy_id": V,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": fingerprint,
        },
        {
            "event_id": "e-resolved",
            "at": "2026-12-20T10:10:00Z",
            "discrepancy_id": V,
            "action": "resolved",
            "actor": "person:liam",
            "note": None,
            "value": "1,000",
            "fingerprint": fingerprint,
        },
    ]


def build(a_value="1,000", b_value="10,000", events=(), extra_a=None, with_e=None):
    ra = make_run("a.eml", "ha")
    rb = make_run("b.eml", "hb")
    rc = make_run("c.eml", "hc")
    runs = [ra, rb, rc]
    obs = [
        make_obs(ra, "Alder", a_value, "m1"),
        make_obs(rb, "Alder", b_value, "m2"),
        make_obs(rc, "Brook", "2,500", "m3"),
        make_obs(rc, "Brook", "2500", "m4"),
    ]
    if extra_a is not None:
        obs.append(make_obs(ra, "Alder", extra_a, "m1"))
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
    if with_e is not None:
        re_ = make_run("e.eml", "he", "2026-12-20T10:30:00Z")
        runs.append(re_)
        oe = make_obs(re_, "Alder", with_e, "m5")
        obs.append(oe)
        current["e.eml"] = "he"
        said["e.eml"] = {"m5": ["2026-02-01T09:00:00Z", "time", "eve"]}
    Ledger = ledger_class()
    ledger = Ledger(runs=runs, observations=obs, events=list(events))
    detection = discrepancy_detector.detect(ledger, current, now=NOW, said=said)
    return detection, oe


def claim_of(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def values_of(detection, key):
    return [field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == key]


def disc_by_id(detection, did):
    return [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == did]


def events_for(detection, did):
    return [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == did]


def test_no_events_separator_spellings_are_one_value():
    detection, _ = build()
    V = v_id()
    alder = claim_of(detection, ALDER_KEY)
    assert values_of(detection, ALDER_KEY) == ["1000", "10000"]
    assert field(alder, "current_value") == "10000"
    vs = disc_by_id(detection, V)
    assert len(vs) == 1
    assert field(vs[0], "kind") == "value_conflict"
    assert field(vs[0], "status") == "open"
    assert list(field(vs[0], "values")) == ["1000", "10000"]

    claim_of(detection, BROOK_KEY)
    assert values_of(detection, BROOK_KEY) == ["2500"]
    brook_conflicts = [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == BROOK_KEY and field(d, "kind") == "value_conflict"
    ]
    assert brook_conflicts == []


def test_saved_grouped_fingerprint_keeps_resolution():
    detection, _ = build(events=make_events("1,000|10,000"))
    V = v_id()
    vs = disc_by_id(detection, V)
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(detection, V) == []
    assert field(claim_of(detection, ALDER_KEY), "current_value") == "1,000"


def test_saved_fingerprint_in_other_order_matches():
    detection, _ = build(events=make_events("10,000|1,000"))
    V = v_id()
    vs = disc_by_id(detection, V)
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(detection, V) == []


def test_saved_fingerprint_with_other_values_reopens():
    detection, _ = build(events=make_events("1,000|12,000"))
    V = v_id()
    reopened = [e for e in events_for(detection, V) if field(e, "action") == "reopened"]
    assert len(reopened) == 1


def test_saved_fingerprint_with_duplicate_spellings_matches():
    detection, _ = build(
        a_value="1000", b_value="5000", events=make_events("1,000|1000|5000"), extra_a="1,000"
    )
    V = v_id()
    vs = disc_by_id(detection, V)
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(detection, V) == []


def test_conflict_resolved_only_by_spelling_goes_quietly():
    detection, _ = build(b_value="1000", events=make_events("1,000|1000"))
    V = v_id()
    assert disc_by_id(detection, V) == []
    assert events_for(detection, V) == []
    assert field(claim_of(detection, ALDER_KEY), "current_value") == "1,000"


def test_values_containing_bar_match_saved_fingerprint():
    detection, _ = build(a_value="a|b", b_value="c", events=make_events("a|b|c"))
    V = v_id()
    vs = disc_by_id(detection, V)
    assert len(vs) == 1
    assert field(vs[0], "status") == "resolved"
    assert events_for(detection, V) == []


def test_newer_statement_of_resolved_value_in_other_spelling_does_not_reopen():
    detection, _ = build(events=make_events("1,000|10,000"), with_e="1000")
    V = v_id()
    reopened = [e for e in events_for(detection, V) if field(e, "action") == "reopened"]
    assert reopened == []


def test_newer_statement_of_other_value_reopens():
    detection, oe = build(events=make_events("1,000|10,000"), with_e="1,200")
    V = v_id()
    reopened = [e for e in events_for(detection, V) if field(e, "action") == "reopened"]
    assert len(reopened) == 1
    fp = field(reopened[0], "fingerprint")
    assert isinstance(fp, str)
    assert fp.endswith("|after " + oe["observation_id"])