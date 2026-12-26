# hotdocs-criterion: sha256:1f9e456954db17f83722b3421c81ad4f5ff326eb47c48674a7a7a98620e05554
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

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


def _candidate_paths():
    roots = [Path(os.getcwd())]
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p.parent)
                break
    except Exception:
        pass
    out = []
    for root in roots:
        base = root / "gen" / "fact-ledger"
        out.append(base / "fact_ledger.py")
        out.append(base / "fact_ledger" / "__init__.py")
    return out


_FL_CACHE = []


def _fact_ledger():
    if _FL_CACHE:
        return _FL_CACHE[0]
    module = None
    for path in _candidate_paths():
        if not path.is_file():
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
    _FL_CACHE.append(module)
    return module


def _make_ledger(runs, observations, events):
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return _LocalLedger(runs=runs, observations=observations, events=events)


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}
# claim_key per fact-ledger: attribute|<entity type>|<normalized name>|<normalized attribute>
CLAIM_KEY = "attribute|project|alpha|cost"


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
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + run_id,
        "started_at": STARTED,
    }


def _obs(obs_id, run_id, message_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": CLAIM_KEY,
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(o2_quote, o2_value):
    f1 = _fact("a", "The budget is 2,000.", "2000")
    f2 = _fact("b", o2_quote, o2_value)
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    observations = [_obs("o1", "r1", "a1", f1), _obs("o2", "r2", "b1", f2)]
    return _make_ledger(runs, observations, [])


def _said(b_time):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": [b_time, "time", "pA"]},
    }


def _detect(ledger, said):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=said)


def _claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(claims) == 1
    return claims[0]


def _value_conflicts(detection):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CLAIM_KEY
    ]


def test_marked_past_counts_as_undated():
    det = _detect(_ledger("We used to budget 1,000 for it.", "1000"), _said("2024-06-01T10:00:00Z"))
    assert field(_claim(det), "current_value") == "2000"
    vcs = _value_conflicts(det)
    assert len(vcs) == 1
    vc = vcs[0]
    assert (field(vc, "kind"), field(vc, "status")) == ("value_conflict", "open")
    assert field(vc, "suggested_check").endswith("(b gives it as a past figure)")


@pytest.mark.parametrize(
    "quote, value, expected",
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
    det = _detect(_ledger(quote, value), _said("2024-06-01T10:00:00Z"))
    assert field(_claim(det), "current_value") == expected


@pytest.mark.parametrize(
    "b_time",
    ["2099-01-01T00:00:00Z", "1970-01-01T00:00:00Z"],
)
def test_impossible_said_time_counts_as_undated(b_time):
    det = _detect(_ledger("The budget is 1,000.", "1000"), _said(b_time))
    assert field(_claim(det), "current_value") == "2000"
    vcs = _value_conflicts(det)
    assert len(vcs) == 1
    vc = vcs[0]
    assert (field(vc, "kind"), field(vc, "status")) == ("value_conflict", "open")
    assert field(vc, "suggested_check").endswith("(b has an impossible date " + b_time + ")")


def test_said_time_within_a_day_of_now_is_possible():
    det = _detect(_ledger("The budget is 1,000.", "1000"), _said("2026-12-21T10:00:00Z"))
    assert field(_claim(det), "current_value") == "1000"
    assert _value_conflicts(det) == []