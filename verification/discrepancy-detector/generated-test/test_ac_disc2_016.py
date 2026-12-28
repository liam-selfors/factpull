# hotdocs-criterion: sha256:225091dbda1e5896e3f7f9eb58c8748f732c1d49be3ae821cdef548c4a3e4873
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_fact_ledger_path():
    candidates = []
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p)
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        candidates.append(cwd_gen)
    for gen in candidates:
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_FACT_LEDGER = []


def _fact_ledger():
    if _FACT_LEDGER:
        return _FACT_LEDGER[0]
    module = None
    path = _find_fact_ledger_path()
    if path is not None:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    module = existing
            except OSError:
                module = None
        if module is None:
            try:
                module = load_module(str(path), "fact_ledger")
            except Exception:
                module = None
    _FACT_LEDGER.append(module)
    return module


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    )


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": STARTED,
    }


def _fact(source_id, quote, value):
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
            "location": {"start": 0, "end": len(quote)},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _key_of(fact):
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "claim_key"):
        return fl.claim_key(fact)
    return _claim_key(fact)


def _obs(obs_id, run_id, message_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _key_of(fact),
        "fact": fact,
        "message_id": message_id,
    }


def build_ledger(o2_quote, o2_value):
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    f1 = _fact("a", "The budget is 2,000.", "2000")
    f2 = _fact("b", o2_quote, o2_value)
    observations = [_obs("o1", "r1", "a1", f1), _obs("o2", "r2", "b1", f2)]
    fl = _fact_ledger()
    cls = getattr(fl, "Ledger", None) if fl is not None else None
    if cls is None:
        cls = _LocalLedger
    return cls(runs=runs, observations=observations, events=[])


def _target_key():
    return _key_of(_fact("a", "x", "2000"))


def _said(b_time):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": [b_time, "time", "pA"]},
    }


def _detect(ledger, said):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=said)


def _claim(detection):
    key = _target_key()
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, [field(c, "claim_key") for c in field(detection, "claims")]
    return matches[0]


def _discs(detection, kind):
    key = _target_key()
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == kind
    ]


def test_past_marked_observation_counts_as_undated():
    ledger = build_ledger("We used to budget 1,000 for it.", "1000")
    detection = _detect(ledger, _said("2024-06-01T10:00:00Z"))
    assert field(_claim(detection), "current_value") == "2000"
    conflicts = _discs(detection, "value_conflict")
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "open"
    assert field(conflicts[0], "suggested_check").endswith("(b gives it as a past figure)")


@pytest.mark.parametrize(
    "quote,value,expected",
    [
        ("It is 2,500 instead of 1,000 now.", "2500", "2500"),
        ("It is 2,500 instead of 1,000 now.", "1000", "2000"),
        ("Originally 1,000, now 2,500.", "2500", "2500"),
        ("Originally 1,000, now 2,500.", "1000", "2000"),
        ("The cost is no longer 1000.", "1000", "2000"),
        ("Previously the plan said 1000.", "1000", "2000"),
        ("Previously we said it would cost 1000.", "1000", "1000"),
        ("It used to be 1k.", "1000", "1000"),
        ("We used to say it is 1000.", "1000", "1000"),
    ],
)
def test_marked_past_table(quote, value, expected):
    ledger = build_ledger(quote, value)
    detection = _detect(ledger, _said("2024-06-01T10:00:00Z"))
    assert field(_claim(detection), "current_value") == expected


@pytest.mark.parametrize(
    "b_time",
    ["2099-01-01T00:00:00Z", "1970-01-01T00:00:00Z"],
)
def test_impossible_date_counts_as_undated(b_time):
    ledger = build_ledger("The budget is 1,000.", "1000")
    detection = _detect(ledger, _said(b_time))
    assert field(_claim(detection), "current_value") == "2000"
    conflicts = _discs(detection, "value_conflict")
    assert len(conflicts) == 1
    assert field(conflicts[0], "status") == "open"
    assert field(conflicts[0], "suggested_check").endswith("(b has an impossible date " + b_time + ")")


def test_date_within_a_day_of_now_is_possible():
    ledger = build_ledger("The budget is 1,000.", "1000")
    detection = _detect(ledger, _said("2026-12-21T10:00:00Z"))
    assert field(_claim(detection), "current_value") == "1000"
    assert _discs(detection, "value_conflict") == []