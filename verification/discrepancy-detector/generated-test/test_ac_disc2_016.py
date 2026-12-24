# hotdocs-criterion: sha256:fd62df6f1489089d1c17e10bae568bf2f0e201753ef0a83b7b89ed63ca78bf66
"""AC-DISC2-016: detect places statements by their said times; marked-past
and impossibly dated observations count as undated (R-DISC2-006)."""

import dataclasses
import importlib.util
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


def _find_fact_ledger():
    here = Path(discrepancy_detector.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    candidates = []
    cwd_base = Path(".").resolve() / "gen" / "fact-ledger"
    candidates.append(cwd_base)
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                existing = sys.modules.get("fact_ledger")
                if existing is not None and getattr(existing, "__file__", None):
                    try:
                        if Path(existing.__file__).resolve() == path.resolve():
                            return existing
                    except OSError:
                        pass
                return load_module(str(path), "fact_ledger")
    return None


_FL = _find_fact_ledger()


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def make_ledger(runs, observations, events):
    if _FL is not None and hasattr(_FL, "Ledger"):
        return _FL.Ledger(runs=runs, observations=observations, events=events)
    return _LocalLedger(runs=runs, observations=observations, events=events)


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    if _FL is not None and hasattr(_FL, "claim_key"):
        return _FL.claim_key(fact)
    return "|".join(
        [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    )


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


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
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _obs(obs_id, run_id, message_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


O1_QUOTE = "The budget is 2,000."
CURRENT = {"a": "ha", "b": "hb"}


def build_ledger(o2_quote, o2_value):
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    observations = [
        _obs("o1", "r1", "a1", _fact("a", O1_QUOTE, "2000")),
        _obs("o2", "r2", "b1", _fact("b", o2_quote, o2_value)),
    ]
    return make_ledger(runs, observations, [])


KEY = claim_key(_fact("a", O1_QUOTE, "2000"))


def said_with(b_time):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
        "b": {"b1": [b_time, "time"]},
    }


def run_detect(ledger, said):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=said)


def the_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == KEY]
    assert len(claims) == 1, claims
    return claims[0]


def discs_of(detection, kind):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == KEY
    ]


def test_marked_past_counts_as_undated():
    ledger = build_ledger("We used to budget 1,000 for it.", "1000")
    det = run_detect(ledger, said_with("2024-06-01T10:00:00Z"))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1, vcs
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith("(b has no date)")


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
    det = run_detect(ledger, said_with("2024-06-01T10:00:00Z"))
    assert field(the_claim(det), "current_value") == expected


def test_impossible_date_in_future():
    ledger = build_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with("2099-01-01T00:00:00Z"))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1, vcs
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith(
        "(b has an impossible date 2099-01-01T00:00:00Z)"
    )


def test_impossible_date_before_1990():
    ledger = build_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with("1970-01-01T00:00:00Z"))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = discs_of(det, "value_conflict")
    assert len(vcs) == 1, vcs
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith(
        "(b has an impossible date 1970-01-01T00:00:00Z)"
    )


def test_date_within_a_day_of_now_is_possible():
    ledger = build_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with("2026-12-21T10:00:00Z"))
    assert field(the_claim(det), "current_value") == "1000"
    assert discs_of(det, "value_conflict") == []