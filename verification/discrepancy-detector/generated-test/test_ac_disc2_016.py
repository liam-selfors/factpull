# hotdocs-criterion: sha256:69753dedea3d21fd43254f6017bb4541b74eac5ed399874ec2eaae958c5cc359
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


def _fact_ledger_path():
    candidates = [Path(os.getcwd()) / "gen" / "fact-ledger"]
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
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


_LEDGER_CLS = []


def _ledger_cls():
    if _LEDGER_CLS:
        return _LEDGER_CLS[0]
    cls = _LocalLedger
    try:
        path = _fact_ledger_path()
        if path is not None:
            existing = sys.modules.get("fact_ledger")
            mod = None
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        mod = existing
                except OSError:
                    mod = None
            if mod is None:
                mod = load_module(str(path), "fact_ledger")
            if hasattr(mod, "Ledger"):
                cls = mod.Ledger
    except Exception:
        cls = _LocalLedger
    _LEDGER_CLS.append(cls)
    return cls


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
O1_QUOTE = "The budget is 2,000."
O2_PAST_QUOTE = "We used to budget 1,000 for it."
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


def _obs(obs_id, run_id, message_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(o2_quote, o2_value):
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    f1 = _fact("a", O1_QUOTE, "2000")
    f2 = _fact("b", o2_quote, o2_value)
    observations = [_obs("o1", "r1", "a1", f1), _obs("o2", "r2", "b1", f2)]
    cls = _ledger_cls()
    return cls(runs=runs, observations=observations, events=[]), _claim_key(f1)


def _said(b_time):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": [b_time, "time", "pA"]},
    }


def _detect(o2_quote, o2_value, b_time):
    ledger, key = _ledger(o2_quote, o2_value)
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=_said(b_time))
    claims = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    discs = [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "value_conflict"
    ]
    return claims[0], discs


def test_marked_past_counts_as_undated():
    claim, discs = _detect(O2_PAST_QUOTE, "1000", "2024-06-01T10:00:00Z")
    assert field(claim, "current_value") == "2000"
    assert len(discs) == 1
    assert field(discs[0], "status") == "open"
    assert field(discs[0], "suggested_check").endswith("(b has no date)")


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
    claim, _ = _detect(quote, value, "2024-06-01T10:00:00Z")
    assert field(claim, "current_value") == expected


@pytest.mark.parametrize("b_time", ["2099-01-01T00:00:00Z", "1970-01-01T00:00:00Z"])
def test_impossible_date_counts_as_undated(b_time):
    claim, discs = _detect("The budget is 1,000.", "1000", b_time)
    assert field(claim, "current_value") == "2000"
    assert len(discs) == 1
    assert field(discs[0], "status") == "open"
    assert field(discs[0], "suggested_check").endswith("(b has an impossible date " + b_time + ")")


def test_within_a_day_of_now_is_possible():
    claim, discs = _detect("The budget is 1,000.", "1000", "2026-12-21T10:00:00Z")
    assert field(claim, "current_value") == "1000"
    assert discs == []