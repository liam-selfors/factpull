# hotdocs-criterion: sha256:3f2154f0a74a25af2e23abb2fd188ba0dbf5be9bbc3f7452118f9c7abd2adea1
import importlib.util
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(path, "fact_ledger")


def _evidence(source, quote):
    return {
        "source_id": source,
        "location": {"start": 0, "end": 5},
        "quote": quote,
        "confidence": 0.9,
    }


def _entity_fact(entity_type, name, source, quote):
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
        "evidence": _evidence(source, quote),
    }


def _attribute_fact(entity_type, name, attribute, value, source, quote):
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
        "evidence": _evidence(source, quote),
    }


def _run(run_id, source, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": "m0",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _build_ledger(fact_ledger):
    runs = [
        _run("ra", "a", "ha"),
        _run("rb", "b", "hb"),
        _run("rx", "a", "hx"),
    ]
    sources = {"ra": "a", "rb": "b", "rx": "a"}
    specs = [
        ("x1", "ra", _entity_fact("action_item", "Reallocate to Llodra", sources["ra"], "reallocate to me")),
        ("x2", "rb", _attribute_fact("decision", "Deal allocation", "owner", "Jeff Ader", sources["rb"],
                                     "to Jeff Ader after all")),
        ("x3", "rb", _entity_fact("person", "Jeff Ader", sources["rb"], "Jeff")),
        ("x4", "rx", _entity_fact("risk", "Old", sources["rx"], "q")),
        ("x5", "ra", _entity_fact("risk", "Late", sources["ra"], "late")),
        ("x6", "rb", _entity_fact("decision", "Ship", sources["rb"], "ship")),
    ]
    observations = []
    for obs_id, run_id, fact in specs:
        observations.append({
            "observation_id": obs_id,
            "run_id": run_id,
            "claim_key": fact_ledger.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fact_ledger.Ledger(runs=runs, observations=observations, events=[])


def _make_stub(response):
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return response

    return stub, calls


RESPONSE = {"pairs": [
    {"a": 2, "b": 1, "confidence": 0.9},
    {"a": 1, "b": 2, "confidence": 0.9},
    {"a": 1, "b": 3, "confidence": 0.9},
    {"a": 4, "b": 4, "confidence": 0.9},
    {"a": 4, "b": 9, "confidence": 0.9},
    {"a": 4, "b": 3, "confidence": 0.5},
    {"a": 4, "b": 2, "confidence": 0.8},
    {"a": 3, "b": 4, "confidence": 0.7},
]}

EXPECTED_PROMPT = (
    "1. action_item \"Reallocate to Llodra\" | \"reallocate to me\" | a\n"
    "2. decision \"Deal allocation\": owner = Jeff Ader | \"to Jeff Ader after all\" | b\n"
    "3. risk \"Late\" | \"late\" | a\n"
    "4. decision \"Ship\" | \"ship\" | b"
)

EXPECTED_RESULT = [
    ["attribute|decision|deal allocation|owner", "entity|action_item|reallocate to llodra"],
    ["entity|risk|late", "entity|decision|ship"],
]


def test_ac_cmatch_004_find_contradictions_candidates_call_and_kept_pairs():
    repo_root = str(_tool_root())
    fact_ledger = _load_fact_ledger(repo_root)
    ledger = _build_ledger(fact_ledger)

    stub, calls = _make_stub(RESPONSE)
    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c", repo_root=repo_root
    )

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (claim_matcher.CONTRA_PROMPT, EXPECTED_PROMPT, claim_matcher.CONTRA_SCHEMA)
    assert args[1] == EXPECTED_PROMPT
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    assert [list(p) for p in result] == EXPECTED_RESULT
    assert result == EXPECTED_RESULT


def test_ac_cmatch_004_find_contradictions_no_model_returns_empty_without_call():
    repo_root = str(_tool_root())
    fact_ledger = _load_fact_ledger(repo_root)
    ledger = _build_ledger(fact_ledger)

    stub, calls = _make_stub(RESPONSE)
    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model=None, call=stub, repo_root=repo_root
    )

    assert result == []
    assert calls == []