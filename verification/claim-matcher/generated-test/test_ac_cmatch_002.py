# hotdocs-criterion: sha256:0b62f0cf8b77030771a831fee72a3da3fa80f3edb67f26d09204f99c07f053b8
import copy
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _find_dep(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path(".").resolve() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    try:
        here = Path(claim_matcher.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / slug)
                break
    except Exception:
        pass
    for base in candidates:
        path = _dep_path(base, module_name)
        if path is not None:
            return path, module_name
    return None, module_name


def _load_dep(slug):
    try:
        path, module_name = _find_dep(slug)
        if path is None:
            return None
        existing = sys.modules.get(module_name)
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        return load_module(str(path), module_name)
    except Exception:
        return None


_fact_ledger = _load_dep("fact-ledger")


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def make_ledger(runs, observations, events):
    cls = getattr(_fact_ledger, "Ledger", None) if _fact_ledger is not None else None
    if cls is None:
        cls = _LocalLedger
    return cls(runs=runs, observations=observations, events=events)


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        return "|".join(["entity", fact["entity_type"], normalize(fact["entity_name"])])
    if kind == "attribute":
        return "|".join(["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                         normalize(fact["attribute"])])
    return "|".join(["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                     normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_run(source_id, content_hash, tag):
    rid = run_id(source_id, content_hash, "mx", "v1", 1, tag)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "mx",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": tag,
        "started_at": "2026-01-01T00:00:00Z",
    }


def evidence(source_id, quote):
    return {
        "source_id": source_id,
        "location": {"start": 0, "end": 5},
        "quote": quote,
        "confidence": 0.9,
    }


def attr_fact(etype, name, attribute, value, source_id, quote):
    return {
        "kind": "attribute",
        "entity_type": etype,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id, quote),
    }


def entity_fact(etype, name, source_id, quote):
    return {
        "kind": "entity",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id, quote),
    }


def make_obs(run, fact, n):
    return {
        "observation_id": observation_id(run["run_id"], fact) + "" if n is None else observation_id(run["run_id"] + str(n), fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build_main():
    rm = make_run("m", "hm", "dm")
    re_ = make_run("e", "he", "de")
    rx = make_run("m", "hx", "dx")
    f1 = attr_fact("risk", "CMP deal misallocated", "amount", "$5 MM", "m", "The $5 MM of orig value")
    g1 = make_obs(rm, f1, 1)
    g2 = make_obs(re_, attr_fact("decision", "Original value", "value", "$4 MM", "e", "is $4 MM, not $5 MM"), 2)
    g3 = make_obs(re_, attr_fact("decision", "Allocation", "owner", "Jeff Ader", "e", "allocated to Jeff Ader"), 3)
    g4 = make_obs(rx, attr_fact("risk", "Old", "x", "1", "m", "q"), 4)
    g5 = make_obs(re_, entity_fact("decision", "Original value", "e", "q"), 5)
    g6 = make_obs(rm, copy.deepcopy(f1), 6)
    return [rm, re_, rx], {"g1": g1, "g2": g2, "g3": g3, "g4": g4, "g5": g5, "g6": g6}


def make_stub(reply):
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return copy.deepcopy(reply)

    return stub, calls


GROUPS_REPLY = {"groups": [
    {"members": [2, 1, 1], "confidence": 0.9},
    {"members": [3, 1], "confidence": 0.95},
    {"members": [3, 9], "confidence": 0.9},
    {"members": [1, 3], "confidence": 0.5},
]}

ORDER = ["g1", "g2", "g3", "g4", "g5", "g6"]


def test_model_call_and_groups_applied():
    runs, obs = build_main()
    ledger = make_ledger(runs, [obs[k] for k in ORDER], [])
    stub, calls = make_stub(GROUPS_REPLY)
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub, cache_dir="c")

    expected_prompt = (
        "1. risk \"CMP deal misallocated\": amount = $5 MM | \"The $5 MM of orig value\" | m\n"
        "2. decision \"Original value\": value = $4 MM | \"is $4 MM, not $5 MM\" | e\n"
        "3. decision \"Allocation\": owner = Jeff Ader | \"allocated to Jeff Ader\" | e"
    )
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (claim_matcher.ALIGN_PROMPT, expected_prompt, claim_matcher.ALIGN_SCHEMA)
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    out = list(field(result, "observations"))
    assert len(out) == 6
    by = dict(zip(ORDER, out))
    assert field(by["g2"], "claim_key") == "attribute|risk|cmp deal misallocated|amount"
    assert field(by["g2"], "raw_claim_key") == "attribute|decision|original value|value"
    for k in ["g1", "g3", "g4", "g5", "g6"]:
        assert field(by[k], "claim_key") == field(by[k], "raw_claim_key")
        assert field(by[k], "raw_claim_key") == obs[k]["claim_key"]


def test_no_call_when_model_none():
    runs, obs = build_main()
    ledger = make_ledger(runs, [obs[k] for k in ORDER], [])
    stub, calls = make_stub(GROUPS_REPLY)
    result = claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model=None, call=stub)
    assert calls == []
    out = list(field(result, "observations"))
    by = dict(zip(ORDER, out))
    assert field(by["g2"], "claim_key") == "attribute|decision|original value|value"


def test_no_call_with_fewer_than_two_candidates():
    runs, obs = build_main()
    ledger = make_ledger(runs, [obs["g1"], obs["g4"]], [])
    stub, calls = make_stub(GROUPS_REPLY)
    claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub)
    assert calls == []


def test_batches_of_300():
    run = make_run("s", "h", "ds")
    observations = [
        make_obs(run, attr_fact("t", "x", "a" + str(i), "v", "s", "q"), i)
        for i in range(1, 302)
    ]
    ledger = make_ledger([run], observations, [])
    stub, calls = make_stub({"groups": []})
    claim_matcher.canonicalize(ledger, {"s": "h"}, model="m1", call=stub)
    assert len(calls) == 2
    first_prompt = calls[0][0][1]
    second_prompt = calls[1][0][1]
    assert len(first_prompt.split("\n")) == 300
    assert second_prompt == "1. t \"x\": a301 = v | \"q\" | s"