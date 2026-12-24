# hotdocs-criterion: sha256:456498b497ae7744a9d1ccbed00fea5637a18be56383bc4c509953c3aa8a4432
"""AC-DISC2-016: marked-past and impossibly dated statements count as undated (R-DISC2-006)."""

import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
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


@dataclass(eq=True)
class _FallbackLedger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _find_fact_ledger_path():
    candidates = []
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    try:
        existing = sys.modules.get("fact_ledger")
        path = _find_fact_ledger_path()
        if path is None:
            return _FallbackLedger
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _FallbackLedger)
        module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _FallbackLedger)
    except Exception:
        return _FallbackLedger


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
KEY = "attribute|project|alpha|cost"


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


def _fact(source_id, value, quote):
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


def _obs(obs_id, run_id, message_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def make_ledger(o2_quote, o2_value):
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    f1 = _fact("a", "2000", "The budget is 2,000.")
    f2 = _fact("b", o2_value, o2_quote)
    observations = [_obs("o1", "r1", "a1", f1), _obs("o2", "r2", "b1", f2)]
    Ledger = _ledger_class()
    return Ledger(runs=runs, observations=observations, events=[])


def said_with_b(b_said):
    return {"a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]}, "b": {"b1": b_said}}


def run_detect(ledger, said):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=said)


def the_claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == KEY]
    assert len(claims) == 1
    return claims[0]


def value_conflicts(detection):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == KEY
    ]


def test_marked_past_counts_as_undated():
    ledger = make_ledger("We used to budget 1,000 for it.", "1000")
    det = run_detect(ledger, said_with_b(["2024-06-01T10:00:00Z", "time", "pA"]))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = value_conflicts(det)
    assert len(vcs) == 1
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
    ledger = make_ledger(quote, value)
    det = run_detect(ledger, said_with_b(["2024-06-01T10:00:00Z", "time", "pA"]))
    assert field(the_claim(det), "current_value") == expected


def test_impossible_future_date():
    ledger = make_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with_b(["2099-01-01T00:00:00Z", "time", "pA"]))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith("(b has an impossible date 2099-01-01T00:00:00Z)")


def test_impossible_past_date():
    ledger = make_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with_b(["1970-01-01T00:00:00Z", "time", "pA"]))
    assert field(the_claim(det), "current_value") == "2000"
    vcs = value_conflicts(det)
    assert len(vcs) == 1
    assert field(vcs[0], "suggested_check").endswith("(b has an impossible date 1970-01-01T00:00:00Z)")


def test_date_within_a_day_of_now_is_possible():
    ledger = make_ledger("The budget is 1,000.", "1000")
    det = run_detect(ledger, said_with_b(["2026-12-21T10:00:00Z", "time", "pA"]))
    assert field(the_claim(det), "current_value") == "1000"
    assert value_conflicts(det) == []