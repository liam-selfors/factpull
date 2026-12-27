# hotdocs-criterion: sha256:5ef2eacc2c706c12c92897508cd34d3a6473cfc4bba7a98f3ee7bd33d66f050f
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fact_ledger():
    gen = None
    for p in Path(discrepancy_detector.__file__).resolve().parents:
        if p.name == "gen":
            gen = p
            break
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), "fact_ledger")


FL = _fact_ledger()


def norm(t):
    if t is None:
        return ""
    return " ".join(t.casefold().split())


def claim_key_of(fact):
    if FL is not None:
        return FL.claim_key(fact)
    return "|".join(["attribute", fact["entity_type"], norm(fact["entity_name"]), norm(fact["attribute"])])


def make_ledger(runs, observations, events):
    if FL is not None and hasattr(FL, "Ledger"):
        return FL.Ledger(runs=runs, observations=observations, events=events)
    return SimpleNamespace(runs=runs, observations=observations, events=events)


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def run(rid, source, h):
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source,
        "content_hash": h,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + rid,
        "started_at": STARTED,
    }


def fact(source, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Project Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def obs(oid, rid, source, mid, value):
    f = fact(source, value)
    return {
        "observation_id": oid,
        "run_id": rid,
        "claim_key": claim_key_of(f),
        "fact": f,
        "message_id": mid,
    }


KEY = claim_key_of(fact("march.eml", "2000"))

SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def first_ledger():
    runs = [run("r1", "march.eml", "h1"), run("r2", "january.eml", "h2")]
    observations = [
        obs("o1", "r1", "march.eml", "m1", "2000"),
        obs("o2", "r2", "january.eml", "j1", "1000"),
    ]
    return make_ledger(runs, observations, []), {"march.eml": "h1", "january.eml": "h2"}


def third_ledger():
    runs = [
        run("r1", "march.eml", "h1"),
        run("r2", "january.eml", "h2"),
        run("r3", "notes.txt", "h3"),
    ]
    observations = [
        obs("o1", "r1", "march.eml", "m1", "2000"),
        obs("o2", "r2", "january.eml", "j1", "1000"),
        obs("o3", "r3", "notes.txt", None, "1500"),
    ]
    return make_ledger(runs, observations, []), {"march.eml": "h1", "january.eml": "h2", "notes.txt": "h3"}


def claim(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == KEY]
    assert len(matches) == 1
    return matches[0]


def discs(det, kind=None):
    out = [d for d in field(det, "discrepancies") if field(d, "claim_key") == KEY]
    if kind is not None:
        out = [d for d in out if field(d, "kind") == kind]
    return out


def all_kinds(det):
    return [field(d, "kind") for d in field(det, "discrepancies")]


def test_same_speaker_later_value_is_superseded():
    ledger, current = first_ledger()
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=SAID)
    assert field(claim(det), "current_value") == "2000"
    assert "value_conflict" not in all_kinds(det)
    sup = discs(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_runs_tie_and_conflict():
    ledger, current = first_ledger()
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=None)
    assert field(claim(det), "current_value") == "1000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_statement_never_replaces_dated_one():
    ledger, current = third_ledger()
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=SAID)
    assert field(claim(det), "current_value") == "2000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1500", "2000"]
    assert field(d, "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value."
        " (notes.txt has no date)"
    )


def test_same_month_is_same_time():
    ledger, current = first_ledger()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(claim(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    ledger, current = first_ledger()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    ledger, current = first_ledger()
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said)
    assert "value_conflict" not in all_kinds(det)
    assert field(claim(det), "current_value") == "2000"