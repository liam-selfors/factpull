# hotdocs-criterion: sha256:0301f02171c1862b20639ac9402e16e1d3078dbbb9581681236f7350d5ec93d0
import copy
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import claim_matcher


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
        gen = None
        for p in Path(claim_matcher.__file__).resolve().parents:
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
        return load_module(path, "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def make_ledger(runs, observations, events):
    cls = _ledger_class()
    return cls(runs=runs, observations=observations, events=events)


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "mx",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _evidence(source_id, quote):
    return {
        "source_id": source_id,
        "location": {"start": 0, "end": 5},
        "quote": quote,
        "confidence": 0.9,
    }


def _attr_fact(entity_type, entity_name, attribute, value, quote, source_id):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, quote),
    }


def _entity_fact(entity_type, entity_name, quote, source_id):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, quote),
    }


def _obs(run_id, fact):
    return {
        "observation_id": observation_id(run_id, fact),
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


class Stub:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, dict(kwargs)))
        return copy.deepcopy(self.response)


GROUPS = {"groups": [
    {"members": [2, 1, 1], "confidence": 0.9},
    {"members": [3, 1], "confidence": 0.95},
    {"members": [3, 9], "confidence": 0.9},
    {"members": [1, 3], "confidence": 0.5},
]}


def _observations():
    g1 = _obs("rm", _attr_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value", "m"))
    g2 = _obs("re", _attr_fact("decision", "Original value", "value", "$4 MM", "is $4 MM, not $5 MM", "e"))
    g3 = _obs("re", _attr_fact("decision", "Allocation", "owner", "Jeff Ader", "allocated to Jeff Ader", "e"))
    g4 = _obs("rx", _attr_fact("risk", "Old", "x", "1", "q", "m"))
    g5 = _obs("re", _entity_fact("decision", "Original value", "q", "e"))
    g6 = _obs("rm", _attr_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value", "m"))
    return [g1, g2, g3, g4, g5, g6]


def _runs():
    return [_run("rm", "m", "hm"), _run("re", "e", "he"), _run("rx", "m", "hx")]


@pytest.fixture(autouse=True)
def _cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def test_align_call_and_groups_applied():
    ledger = make_ledger(_runs(), _observations(), [])
    stub = Stub(GROUPS)
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub, cache_dir="c")

    expected_prompt = (
        "1. risk \"CMP deal misallocated\": amount = $5 MM | \"The $5 MM of orig value\" | m\n"
        "2. decision \"Original value\": value = $4 MM | \"is $4 MM, not $5 MM\" | e\n"
        "3. decision \"Allocation\": owner = Jeff Ader | \"allocated to Jeff Ader\" | e"
    )
    assert len(stub.calls) == 1
    args, kwargs = stub.calls[0]
    assert args == (claim_matcher.ALIGN_PROMPT, expected_prompt, claim_matcher.ALIGN_SCHEMA)
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    obs = field(result, "observations")
    assert len(obs) == 6
    g2 = obs[1]
    assert field(g2, "claim_key") == "attribute|risk|cmp deal misallocated|amount"
    assert field(g2, "raw_claim_key") == "attribute|decision|original value|value"
    for i in (0, 2, 3, 4, 5):
        assert field(obs[i], "claim_key") == field(obs[i], "raw_claim_key")


def test_no_call_when_model_none():
    ledger = make_ledger(_runs(), _observations(), [])
    stub = Stub(GROUPS)
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model=None, call=stub)
    assert stub.calls == []
    obs = field(result, "observations")
    assert field(obs[1], "claim_key") == "attribute|decision|original value|value"


def test_no_call_with_fewer_than_two_candidates():
    allobs = _observations()
    ledger = make_ledger(_runs(), [allobs[0], allobs[3]], [])
    stub = Stub(GROUPS)
    claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub)
    assert stub.calls == []


def test_batches_of_300():
    runs = [_run("rs", "s", "h")]
    observations = [
        _obs("rs", _attr_fact("t", "x", "a" + str(i), "v", "q", "s"))
        for i in range(1, 302)
    ]
    ledger = make_ledger(runs, observations, [])
    stub = Stub({"groups": []})
    claim_matcher.canonicalize(ledger, {"s": "h"}, model="m1", call=stub)
    assert len(stub.calls) == 2
    first_prompt = stub.calls[0][0][1]
    second_prompt = stub.calls[1][0][1]
    assert len(first_prompt.split("\n")) == 300
    assert second_prompt == "1. t \"x\": a301 = v | \"q\" | s"