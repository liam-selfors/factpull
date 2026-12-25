# hotdocs-criterion: sha256:98a18718c29f35c34b3148cd36f295ff5b3cec60849b0a071d211865a0673761
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_fact_ledger_path():
    candidates = []
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def make_ledger(runs, observations, events):
    path = _find_fact_ledger_path()
    if path is not None:
        mod = None
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    mod = existing
            except OSError:
                mod = None
        if mod is None:
            try:
                mod = load_module(str(path), "fact_ledger")
            except Exception:
                mod = None
        if mod is not None and hasattr(mod, "Ledger"):
            return mod.Ledger(runs=list(runs), observations=list(observations), events=list(events))
    return SimpleNamespace(runs=list(runs), observations=list(observations), events=list(events))


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    raw = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    raw = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"


def make_fact(source_id, value):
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
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_run(source_id, content_hash):
    rid = run_id(source_id, content_hash, "m", "p", 1, "d-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + source_id,
        "started_at": STARTED,
    }


def make_obs(run, value, message_id):
    fact = make_fact(run["source_id"], value)
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


R1 = make_run("march.eml", "h1")
R2 = make_run("january.eml", "h2")
R3 = make_run("notes.txt", "h3")
O1 = make_obs(R1, "2000", "m1")
O2 = make_obs(R2, "1000", "j1")
O3 = make_obs(R3, "1500", None)
KEY = O1["claim_key"]

CURRENT2 = {"march.eml": "h1", "january.eml": "h2"}
CURRENT3 = {"march.eml": "h1", "january.eml": "h2", "notes.txt": "h3"}

SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def ledger2():
    return make_ledger([R1, R2], [O1, O2], [])


def ledger3():
    return make_ledger([R1, R2, R3], [O1, O2, O3], [])


def run_detect(ledger, current, said):
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def the_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == KEY]
    assert len(claims) == 1
    return claims[0]


def discs(detection, kind):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == KEY
    ]


def no_value_conflict(detection):
    assert not [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_same_speaker_later_value_is_superseded():
    det = run_detect(ledger2(), CURRENT2, SAID)
    assert field(the_claim(det), "current_value") == "2000"
    no_value_conflict(det)
    sup = discs(det, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["1000", "2000"]
    assert field(sup[0], "suggested_check") == (
        "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_runs_tie_and_conflict():
    det = run_detect(ledger2(), CURRENT2, None)
    assert field(the_claim(det), "current_value") == "1000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_statement_never_replaces_dated_one():
    det = run_detect(ledger3(), CURRENT3, SAID)
    assert field(the_claim(det), "current_value") == "2000"
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "1500", "2000"]
    assert field(vc[0], "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve "
        "to one value. (notes.txt has no date)"
    )


def test_same_month_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    det = run_detect(ledger2(), CURRENT2, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(the_claim(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    det = run_detect(ledger2(), CURRENT2, said)
    vc = discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    det = run_detect(ledger2(), CURRENT2, said)
    no_value_conflict(det)
    assert field(the_claim(det), "current_value") == "2000"