# hotdocs-criterion: sha256:09d7557dff7af669063694adff107427650871939f2ebf5585b96e2b7afa4428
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    candidates = []
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p / "fact-ledger")
        candidates.append(p / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_LEDGER_CLASS = None


def _ledger_class():
    global _LEDGER_CLASS
    if _LEDGER_CLASS is not None:
        return _LEDGER_CLASS
    cls = None
    try:
        path = _find_fact_ledger_path()
        if path is not None:
            existing = sys.modules.get("fact_ledger")
            module = None
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        module = existing
                except OSError:
                    module = None
            if module is None:
                module = load_module(str(path), "fact_ledger")
            cls = getattr(module, "Ledger", None)
    except Exception:
        cls = None
    _LEDGER_CLASS = cls if cls is not None else _LocalLedger
    return _LEDGER_CLASS


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join([
        "attribute",
        fact["entity_type"],
        _normalize(fact["entity_name"]),
        _normalize(fact["attribute"]),
    ])


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}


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
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def build_ledger(o2_quote, o2_value):
    f1 = _fact("a", "2000", "The budget is 2,000.")
    f2 = _fact("b", o2_value, o2_quote)
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    observations = [_obs("o1", "r1", "a1", f1), _obs("o2", "r2", "b1", f2)]
    ledger = _ledger_class()(runs=runs, observations=observations, events=[])
    return ledger, _claim_key(f1)


def said_with(b_time):
    return {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": [b_time, "time", "pA"]},
    }


def run_detect(o2_quote, o2_value, b_time):
    ledger, key = build_ledger(o2_quote, o2_value)
    detection = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, said=said_with(b_time))
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    return detection, claims[0], key


def value_conflicts(detection, key):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "value_conflict"
    ]


def test_marked_past_counts_as_undated():
    detection, claim, key = run_detect("We used to budget 1,000 for it.", "1000", "2024-06-01T10:00:00Z")
    assert field(claim, "current_value") == "2000"
    vcs = value_conflicts(detection, key)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith("(b gives it as a past figure)")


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
    _, claim, _ = run_detect(quote, value, "2024-06-01T10:00:00Z")
    assert field(claim, "current_value") == expected


@pytest.mark.parametrize("bad_time", ["2099-01-01T00:00:00Z", "1970-01-01T00:00:00Z"])
def test_impossible_date_counts_as_undated(bad_time):
    detection, claim, key = run_detect("The budget is 1,000.", "1000", bad_time)
    assert field(claim, "current_value") == "2000"
    vcs = value_conflicts(detection, key)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith("(b has an impossible date " + bad_time + ")")


def test_date_within_a_day_of_now_is_possible():
    detection, claim, key = run_detect("The budget is 1,000.", "1000", "2026-12-21T10:00:00Z")
    assert field(claim, "current_value") == "1000"
    assert value_conflicts(detection, key) == []