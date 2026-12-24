# hotdocs-criterion: sha256:62ccdbb880f4f1f7bd5bb5904717c9f61cf038e226f62beeb6fc3cd7d78227ea
"""AC-DISC2-016: marked-past quotes count as undated; impossible said times count as none."""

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


FAKE_FACT_LEDGER = '''
import dataclasses
import hashlib
import json
import os

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


class LedgerError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read_file(path):
    out = []
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                raise LedgerError(path + ":" + str(no))
            if not isinstance(rec, dict):
                raise LedgerError(path + ":" + str(no))
            out.append(rec)
    return out


def read(ledger_dir):
    return Ledger(
        runs=_read_file(os.path.join(ledger_dir, FILES[0])),
        observations=_read_file(os.path.join(ledger_dir, FILES[1])),
        events=_read_file(os.path.join(ledger_dir, FILES[2])),
    )


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    current = read(ledger_dir)
    have_runs = set(r["run_id"] for r in current.runs)
    have_obs = set(o["observation_id"] for o in current.observations)
    with open(os.path.join(ledger_dir, FILES[0]), "a", encoding="utf-8") as fh:
        for r in runs:
            if r["run_id"] not in have_runs:
                have_runs.add(r["run_id"])
                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\\n")
    with open(os.path.join(ledger_dir, FILES[1]), "a", encoding="utf-8") as fh:
        for o in observations:
            if o["observation_id"] not in have_obs:
                have_obs.add(o["observation_id"])
                fh.write(json.dumps(o, ensure_ascii=False, sort_keys=True) + "\\n")
    with open(os.path.join(ledger_dir, FILES[2]), "a", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\\n")
'''


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"


@pytest.fixture
def env(tmp_path):
    repo_root = tmp_path / "repo"
    base = repo_root / "gen" / "fact-ledger"
    base.mkdir(parents=True)
    path = base / "fact_ledger.py"
    path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")
    fl = load_module(str(path), "fact_ledger")
    return fl, str(repo_root)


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


def _run(fl, source_id, content_hash):
    rid = fl.run_id(source_id, content_hash, "m", "p", 1, "d-" + source_id)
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


def _obs(fl, run, fact, message_id):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(fl, o2_quote, o2_value):
    r1 = _run(fl, "a", "ha")
    r2 = _run(fl, "b", "hb")
    f1 = _fact("a", "The budget is 2,000.", "2000")
    f2 = _fact("b", o2_quote, o2_value)
    o1 = _obs(fl, r1, f1, "a1")
    o2 = _obs(fl, r2, f2, "b1")
    ledger = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=[])
    return ledger, o1["claim_key"]


def _detect(repo_root, ledger, b1_said):
    said = {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
        "b": {"b1": b1_said},
    }
    return discrepancy_detector.detect(
        ledger,
        {"a": "ha", "b": "hb"},
        now=NOW,
        said=said,
        repo_root=repo_root,
    )


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def _value_conflicts(detection, key):
    return [
        d
        for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == key
    ]


def test_marked_past_counts_as_undated(env):
    fl, repo_root = env
    ledger, key = _ledger(fl, "We used to budget 1,000 for it.", "1000")
    det = _detect(repo_root, ledger, ["2024-06-01T10:00:00Z", "time"])
    assert field(_claim(det, key), "current_value") == "2000"
    vcs = _value_conflicts(det, key)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith("(b has no date)")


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
def test_marked_past_table(env, quote, value, expected):
    fl, repo_root = env
    ledger, key = _ledger(fl, quote, value)
    det = _detect(repo_root, ledger, ["2024-06-01T10:00:00Z", "time"])
    assert field(_claim(det, key), "current_value") == expected


def test_impossible_future_date_counts_as_none(env):
    fl, repo_root = env
    ledger, key = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(repo_root, ledger, ["2099-01-01T00:00:00Z", "time"])
    assert field(_claim(det, key), "current_value") == "2000"
    vcs = _value_conflicts(det, key)
    assert len(vcs) == 1
    assert field(vcs[0], "status") == "open"
    assert field(vcs[0], "suggested_check").endswith(
        "(b has an impossible date 2099-01-01T00:00:00Z)"
    )


def test_impossible_past_date_counts_as_none(env):
    fl, repo_root = env
    ledger, key = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(repo_root, ledger, ["1970-01-01T00:00:00Z", "time"])
    assert field(_claim(det, key), "current_value") == "2000"
    vcs = _value_conflicts(det, key)
    assert len(vcs) == 1
    assert field(vcs[0], "suggested_check").endswith(
        "(b has an impossible date 1970-01-01T00:00:00Z)"
    )


def test_date_within_a_day_of_now_is_possible(env):
    fl, repo_root = env
    ledger, key = _ledger(fl, "The budget is 1,000.", "1000")
    det = _detect(repo_root, ledger, ["2026-12-21T10:00:00Z", "time"])
    assert field(_claim(det, key), "current_value") == "1000"
    assert _value_conflicts(det, key) == []