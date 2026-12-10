# hotdocs-criterion: sha256:0c54885595d960469e321c9530d2ab994b77604df6b3ea8b3b41bfb131401b4d
import dataclasses
import importlib.util
import os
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
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    try:
        here = Path(claim_matcher.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            base = p / "fact-ledger"
            if (base / "fact_ledger.py").is_file():
                return base / "fact_ledger.py"
            if (base / "fact_ledger" / "__init__.py").is_file():
                return base / "fact_ledger" / "__init__.py"
    return None


def make_ledger(runs, observations, events):
    path = _find_fact_ledger_path()
    if path is not None:
        try:
            existing = sys.modules.get("fact_ledger")
            module = None
            if existing is not None and getattr(existing, "__file__", None):
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    module = existing
            if module is None:
                module = load_module(str(path), "fact_ledger")
            return module.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return _FallbackLedger(runs=runs, observations=observations, events=events)


@pytest.fixture(autouse=True)
def _cwd(tmp_path, monkeypatch):
    # No gen/ under the working directory, so dependencies come from the tool root.
    monkeypatch.chdir(tmp_path)


def run(run_id, source, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": "mx",
        "prompt_version": "1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def evidence(source, quote):
    return {"source_id": source, "location": {"start": 0, "end": 5}, "quote": quote, "confidence": 0.9}


def attr_fact(entity_type, name, attribute, value, quote, source):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source, quote),
    }


def entity_fact(entity_type, name, quote, source):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source, quote),
    }


def obs(oid, run_id, fact):
    return {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def runs():
    return [run("rm", "m", "hm"), run("re", "e", "he"), run("rx", "m", "hx")]


def g_obs():
    g1 = obs("g1", "rm", attr_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value", "m"))
    g2 = obs("g2", "re", attr_fact("decision", "Original value", "value", "$4 MM", "is $4 MM, not $5 MM", "e"))
    g3 = obs("g3", "re", attr_fact("decision", "Allocation", "owner", "Jeff Ader", "allocated to Jeff Ader", "e"))
    g4 = obs("g4", "rx", attr_fact("risk", "Old", "x", "1", "q", "m"))
    g5 = obs("g5", "re", entity_fact("decision", "Original value", "q", "e"))
    g6 = obs("g6", "rm", attr_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value", "m"))
    return [g1, g2, g3, g4, g5, g6]


class Stub:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __call__(self, system, prompt, schema, **kwargs):
        self.calls.append((system, prompt, schema, kwargs))
        return self.response


def groups():
    return {"groups": [
        {"members": [2, 1, 1], "confidence": 0.9},
        {"members": [3, 1], "confidence": 0.95},
        {"members": [3, 9], "confidence": 0.9},
        {"members": [1, 3], "confidence": 0.5},
    ]}


def test_model_call_and_groups_applied():
    ledger = make_ledger(runs(), g_obs(), [])
    stub = Stub(groups())
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub, cache_dir="c")

    assert len(stub.calls) == 1
    system, prompt, schema, kwargs = stub.calls[0]
    assert system == claim_matcher.ALIGN_PROMPT
    assert schema == claim_matcher.ALIGN_SCHEMA
    assert kwargs == {"model": "m1", "cache_dir": "c"}
    expected = (
        "1. risk \"CMP deal misallocated\": amount = $5 MM | \"The $5 MM of orig value\" | m\n"
        "2. decision \"Original value\": value = $4 MM | \"is $4 MM, not $5 MM\" | e\n"
        "3. decision \"Allocation\": owner = Jeff Ader | \"allocated to Jeff Ader\" | e"
    )
    assert prompt == expected

    out = field(result, "observations")
    assert len(out) == 6
    g1, g2, g3, g4, g5, g6 = out
    assert field(g2, "claim_key") == "attribute|risk|cmp deal misallocated|amount"
    assert field(g2, "raw_claim_key") == "attribute|decision|original value|value"
    for o in (g1, g3, g4, g5, g6):
        assert field(o, "claim_key") == field(o, "raw_claim_key")


def test_no_call_when_model_none():
    ledger = make_ledger(runs(), g_obs(), [])
    stub = Stub(groups())
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model=None, call=stub)
    assert stub.calls == []
    g2 = field(result, "observations")[1]
    assert field(g2, "claim_key") == "attribute|decision|original value|value"


def test_no_call_with_fewer_than_two_candidates():
    allg = g_obs()
    ledger = make_ledger(runs(), [allg[0], allg[3]], [])
    stub = Stub(groups())
    claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub)
    assert stub.calls == []


def test_batches_of_300():
    observations = []
    for i in range(1, 302):
        fact = attr_fact("t", "x", "a" + str(i), "v", "q", "s")
        observations.append(obs("o" + str(i), "rs", fact))
    ledger = make_ledger([run("rs", "s", "h")], observations, [])
    stub = Stub({"groups": []})
    claim_matcher.canonicalize(ledger, {"s": "h"}, model="m1", call=stub)
    assert len(stub.calls) == 2
    assert len(stub.calls[0][1].split("\n")) == 300
    assert stub.calls[1][1] == "1. t \"x\": a301 = v | \"q\" | s"