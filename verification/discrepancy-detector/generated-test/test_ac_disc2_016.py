# hotdocs-criterion: sha256:11936033fe73fadc4e06c7464776b40bbd1815d4befcbe0ed784e14f8be50e83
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}


def _fact(value, quote, source_id):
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


def _ledger(fl, o2_quote, o2_value):
    runs = [
        {
            "run_id": "r1",
            "kind": "extract",
            "source_id": "a",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "da",
            "started_at": STARTED,
        },
        {
            "run_id": "r2",
            "kind": "extract",
            "source_id": "b",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "db",
            "started_at": STARTED,
        },
    ]
    f1 = _fact("2000", "The budget is 2,000.", "a")
    f2 = _fact(o2_value, o2_quote, "b")
    observations = [
        {
            "observation_id": "o1",
            "run_id": "r1",
            "claim_key": fl.claim_key(f1),
            "fact": f1,
            "message_id": "a1",
        },
        {
            "observation_id": "o2",
            "run_id": "r2",
            "claim_key": fl.claim_key(f2),
            "fact": f2,
            "message_id": "b1",
        },
    ]
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _said(b_entry):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": b_entry},
    }


def _key(fl):
    return fl.claim_key(_fact("2000", "x", "a"))


def _claim(detection, key):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1, claims
    return claims[0]


def _discs(detection, key, kind):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == kind
    ]


def _detect(ledger, said, tmp_path):
    return discrepancy_detector.detect(
        ledger, dict(CURRENT), now=NOW, said=said, repo_root=str(tmp_path)
    )


def test_marked_past_counts_as_undated(tmp_path):
    fl = _fact_ledger()
    ledger = _ledger(fl, "We used to budget 1,000 for it.", "1000")
    det = _detect(ledger, _said(["2024-06-01T10:00:00Z", "time", "pA"]), tmp_path)
    key = _key(fl)
    assert field(_claim(det, key), "current_value") == "2000"
    conflicts = _discs(det, key, "value_conflict")
    assert len(conflicts) == 1
    d = conflicts[0]
    assert (field(d, "kind"), field(d, "status")) == ("value_conflict", "open")
    assert field(d, "suggested_check").endswith("(b gives it as a past figure)")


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
def test_marked_past_table(tmp_path, quote, value, expected):
    fl = _fact_ledger()
    ledger = _ledger(fl, quote, value)
    det = _detect(ledger, _said(["2024-06-01T10:00:00Z", "time", "pA"]), tmp_path)
    assert field(_claim(det, _key(fl)), "current_value") == expected


def test_impossible_future_date(tmp_path):
    fl = _fact_ledger()
    ledger = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(ledger, _said(["2099-01-01T00:00:00Z", "time", "pA"]), tmp_path)
    key = _key(fl)
    assert field(_claim(det, key), "current_value") == "2000"
    conflicts = _discs(det, key, "value_conflict")
    assert len(conflicts) == 1
    d = conflicts[0]
    assert (field(d, "kind"), field(d, "status")) == ("value_conflict", "open")
    assert field(d, "suggested_check").endswith("(b has an impossible date 2099-01-01T00:00:00Z)")


def test_impossible_early_date(tmp_path):
    fl = _fact_ledger()
    ledger = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(ledger, _said(["1970-01-01T00:00:00Z", "time", "pA"]), tmp_path)
    key = _key(fl)
    assert field(_claim(det, key), "current_value") == "2000"
    conflicts = _discs(det, key, "value_conflict")
    assert len(conflicts) == 1
    assert field(conflicts[0], "suggested_check").endswith(
        "(b has an impossible date 1970-01-01T00:00:00Z)"
    )


def test_within_a_day_of_now_is_possible(tmp_path):
    fl = _fact_ledger()
    ledger = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(ledger, _said(["2026-12-21T10:00:00Z", "time", "pA"]), tmp_path)
    key = _key(fl)
    assert field(_claim(det, key), "current_value") == "1000"
    assert _discs(det, key, "value_conflict") == []