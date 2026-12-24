# hotdocs-criterion: sha256:bde0fff07c7c725b5b2eb4d4cbaf2623ec47247ef9be8b14d1fd3c01a50bd7e6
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        gen = None
        for p in here.parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        if (base / "fact_ledger.py").is_file():
            path = base / "fact_ledger.py"
        elif (base / "fact_ledger" / "__init__.py").is_file():
            path = base / "fact_ledger" / "__init__.py"
        else:
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def _hex16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def _observation_id(run_id, fact):
    return _hex16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _run(name, source_id, content_hash):
    return {
        "run_id": _hex16("run|" + name),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + name,
        "started_at": STARTED,
    }


def _obs(run, value, message_id):
    fact = {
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


R1 = _run("r1", "march.eml", "h1")
R2 = _run("r2", "january.eml", "h2")
R3 = _run("r3", "notes.txt", "h3")
O1 = _obs(R1, "2000", "m1")
O2 = _obs(R2, "1000", "j1")
O3 = _obs(R3, "1500", None)
KEY = O1["claim_key"]

SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time"]},
}


def _ledger(third=False):
    runs = [dict(R1), dict(R2)] + ([dict(R3)] if third else [])
    obs = [dict(O1), dict(O2)] + ([dict(O3)] if third else [])
    return _ledger_class()(runs=runs, observations=obs, events=[])


def _current(third=False):
    cur = {"march.eml": "h1", "january.eml": "h2"}
    if third:
        cur["notes.txt"] = "h3"
    return cur


def _detect(tmp_path, said, third=False):
    return discrepancy_detector.detect(
        _ledger(third), _current(third), now=NOW, said=said, repo_root=str(tmp_path)
    )


def _claim(det):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == KEY]
    assert len(matches) == 1
    return matches[0]


def _discs(det, kind):
    return [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == KEY
    ]


def _all_kinds(det):
    return [field(d, "kind") for d in field(det, "discrepancies")]


def test_dated_statements_supersede(tmp_path):
    det = _detect(tmp_path, SAID)
    assert field(_claim(det), "current_value") == "2000"
    assert "value_conflict" not in _all_kinds(det)
    sup = _discs(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "cost changed to 2000 on 2024-03-04; earlier 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_values_conflict(tmp_path):
    det = _detect(tmp_path, None)
    assert field(_claim(det), "current_value") == "1000"
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_source_never_replaces_dated(tmp_path):
    det = _detect(tmp_path, SAID, third=True)
    assert field(_claim(det), "current_value") == "2000"
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "1500", "2000"]
    assert field(vc[0], "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value. "
        "(notes.txt has no date)"
    )


def test_same_month_is_same_time(tmp_path):
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month"]},
    }
    det = _detect(tmp_path, said)
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(_claim(det), "current_value") == "1000"


def test_same_minute_is_same_time(tmp_path):
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time"]},
    }
    det = _detect(tmp_path, said)
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later(tmp_path):
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time"]},
    }
    det = _detect(tmp_path, said)
    assert "value_conflict" not in _all_kinds(det)
    assert field(_claim(det), "current_value") == "2000"