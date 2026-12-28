# hotdocs-criterion: sha256:4234a39d74504de3c5ae5bb7ef092b9ee8d34bf1b67900275d44d04b44baf02b
import copy
import dataclasses
import importlib.util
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


GEN = next(
    (p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"),
    None,
)
REPO_ROOT = str(GEN.parent) if GEN is not None else "."


def _fact_ledger():
    if GEN is None:
        return None
    base = GEN / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


FL = _fact_ledger()


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def make_ledger(runs, observations, events):
    if FL is not None and hasattr(FL, "Ledger"):
        return FL.Ledger(runs=runs, observations=observations, events=events)
    return _FallbackLedger(runs=runs, observations=observations, events=events)


KEY = "attribute|contract|alder|value"
PROJECT_KEY = "attribute|project|alder|value"
PHASE_KEY = "attribute|contract|alder|phase_two_value"
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def run(run_id, source_id, content_hash, kind="extract", model="m", prompt_version="p",
        started_at="2026-12-20T10:00:00Z"):
    return {
        "run_id": run_id,
        "kind": kind,
        "source_id": source_id,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def attr_fact(source_id, entity_type, attribute, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": "Alder",
        "attribute": attribute,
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


def obs(observation_id, run_id, claim_key, message_id, fact, **extra):
    o = {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": claim_key,
        "fact": fact,
        "message_id": message_id,
    }
    o.update(extra)
    return o


def base_parts():
    runs = [run("ra", "a.eml", "ha"), run("rb", "b.eml", "hb")]
    observations = [
        obs("oa", "ra", KEY, "m1", attr_fact("a.eml", "contract", "value", "1000")),
        obs("ob", "rb", KEY, "m2", attr_fact("b.eml", "contract", "value", "10000")),
    ]
    return runs, observations


def detect(ledger, now, **kw):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=now, said=None,
                                       repo_root=REPO_ROOT, **kw)


def event_dict(e):
    if isinstance(e, dict):
        return dict(e)
    names = ["event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint"]
    return {n: getattr(e, n) for n in names}


def first_detection():
    runs, observations = base_parts()
    ledger = make_ledger(runs, observations, [])
    result = detect(ledger, "2026-12-20T11:00:00Z")
    vid = discrepancy_detector.discrepancy_id("value_conflict", KEY)
    matches = [
        d for d in field(result, "discrepancies")
        if field(d, "claim_key") == KEY and field(d, "kind") == "value_conflict"
    ]
    assert len(matches) == 1
    v = matches[0]
    assert field(v, "status") == "open"
    assert field(v, "discrepancy_id") == vid
    opened = [
        e for e in field(result, "new_events")
        if field(e, "discrepancy_id") == vid and field(e, "action") == "opened"
    ]
    assert len(opened) == 1
    return vid, event_dict(opened[0])


def corrected_ledger(opened_event, project_typed=False):
    runs, observations = base_parts()
    ob = observations[1]
    ob["fact"]["value"] = "1000"
    if project_typed:
        ob["fact"]["entity_type"] = "project"
    return make_ledger(runs, observations, [opened_event])


def closed_events(result, vid):
    return [
        e for e in field(result, "new_events")
        if field(e, "discrepancy_id") == vid and field(e, "action") == "closed"
    ]


def test_first_detection_opens_value_conflict():
    first_detection()


def test_correction_closes_with_its_note():
    vid, opened = first_detection()
    ledger = corrected_ledger(opened)
    result = detect(ledger, "2026-12-20T12:00:00Z",
                    closing_notes={KEY: "source corrected: x1"})
    closed = closed_events(result, vid)
    assert len(closed) == 1
    assert field(closed[0], "note") == "source corrected: x1"


def test_no_closing_notes_gives_no_longer_observed():
    vid, opened = first_detection()
    ledger = corrected_ledger(opened)
    result = detect(ledger, "2026-12-20T12:00:00Z", closing_notes=None)
    closed = closed_events(result, vid)
    assert len(closed) == 1
    assert field(closed[0], "note") == "no longer observed"


def test_closing_note_found_through_fact_claim_key():
    vid, opened = first_detection()
    ledger = corrected_ledger(opened, project_typed=True)
    result = detect(ledger, "2026-12-20T12:00:00Z",
                    closing_notes={PROJECT_KEY: "source corrected: x1"})
    closed = closed_events(result, vid)
    assert len(closed) == 1
    assert field(closed[0], "note") == "source corrected: x1"


def test_dispute_gives_correction_conflict():
    runs, observations = base_parts()
    ledger = make_ledger(runs, observations, [])
    disputes = [{
        "claim_key": KEY,
        "source_id": "b.eml",
        "corrections": [
            {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z",
             "note": "invoice", "value": "1000"},
            {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z",
             "note": None, "value": "1200"},
        ],
    }]
    result = detect(ledger, "2026-12-20T11:00:00Z", disputes=disputes)
    matches = [d for d in field(result, "discrepancies")
               if field(d, "kind") == "correction_conflict"]
    assert len(matches) == 1
    d = matches[0]
    assert field(d, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "correction_conflict", KEY + "||x1|x2")
    assert field(d, "claim_key") == KEY
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1200"]
    assert list(field(d, "source_ids")) == ["b.eml"]
    assert list(field(d, "observation_ids")) == ["ob"]
    assert field(d, "suggested_check") == (
        "person:ann corrected this to 1000 on 2026-04-20 (invoice); "
        "person:bo corrected this to 1200 on 2026-04-22. "
        "Settle it: withdraw one with factpull correct --withdraw ID."
    )


def test_entered_run_is_not_a_pass_of_its_source():
    runs, observations = base_parts()
    runs = copy.deepcopy(runs) + [
        run("correction:x3", "a.eml", "ha", kind="correction", model=None,
            prompt_version=None, started_at="2026-12-20T10:30:00Z"),
    ]
    observations = copy.deepcopy(observations) + [
        obs("ox3", "correction:x3", PHASE_KEY, "m1",
            attr_fact("a.eml", "contract", "phase_two_value", "1500"),
            entered_by="person:liam"),
    ]
    ledger = make_ledger(runs, observations, [])
    result = detect(ledger, "2026-12-20T11:00:00Z")
    claims = {field(c, "claim_key"): c for c in field(result, "claims")}
    phase = claims[PHASE_KEY]
    assert field(phase, "support") == 1
    assert field(phase, "runs") == 1
    assert field(phase, "entered") == 1
    value = claims[KEY]
    assert field(value, "runs") == 2
    assert field(value, "entered") == 0
    unstable = [d for d in field(result, "discrepancies")
                if field(d, "claim_key") == KEY and field(d, "kind") == "unstable"]
    assert unstable == []