# hotdocs-criterion: sha256:6a33950b1fc7cf89a100572995fbcde074226219ae58babfb0e419ea87491d3d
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


def _load_fact_ledger():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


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
        "evidence": {
            "source_id": source,
            "location": {"start": 0, "end": 5},
            "quote": quote,
            "confidence": 0.9,
        },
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
        "evidence": {
            "source_id": source,
            "location": {"start": 0, "end": 5},
            "quote": quote,
            "confidence": 0.9,
        },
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


def _build_ledger(fl):
    runs = [_run("ra", "a", "ha"), _run("rb", "b", "hb"), _run("rx", "a", "hx")]
    run_source = {"ra": "a", "rb": "b", "rx": "a"}
    specs = [
        ("x1", "ra", lambda s: _entity_fact("action_item", "Reallocate to Llodra", s, "reallocate to me")),
        ("x2", "rb", lambda s: _attribute_fact("decision", "Deal allocation", "owner", "Jeff Ader", s,
                                               "to Jeff Ader after all")),
        ("x3", "rb", lambda s: _entity_fact("person", "Jeff Ader", s, "Jeff")),
        ("x4", "rx", lambda s: _entity_fact("risk", "Old", s, "q")),
        ("x5", "ra", lambda s: _entity_fact("risk", "Late", s, "late")),
        ("x6", "rb", lambda s: _entity_fact("decision", "Ship", s, "ship")),
    ]
    observations = []
    for obs_id, run_id, make in specs:
        fact = make(run_source[run_id])
        observations.append({
            "observation_id": obs_id,
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _make_stub(reply):
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        calls.append({"args": (system, prompt, schema), "model": model, "cache_dir": cache_dir})
        return reply

    return stub, calls


REPLY = {"pairs": [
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


def test_ac_cmatch_004_find_contradictions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fl = _load_fact_ledger()
    ledger = _build_ledger(fl)

    stub, calls = _make_stub(REPLY)
    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")

    assert len(calls) == 1
    call = calls[0]
    assert call["args"][0] == claim_matcher.CONTRA_PROMPT
    assert call["args"][1] == EXPECTED_PROMPT
    assert call["args"][2] == claim_matcher.CONTRA_SCHEMA
    assert call["model"] == "m1"
    assert call["cache_dir"] == "c"

    assert [list(p) for p in result] == [
        ["attribute|decision|deal allocation|owner", "entity|action_item|reallocate to llodra"],
        ["entity|risk|late", "entity|decision|ship"],
    ]


def test_ac_cmatch_004_no_model_no_call(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fl = _load_fact_ledger()
    ledger = _build_ledger(fl)

    stub, calls = _make_stub(REPLY)
    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model=None, call=stub)

    assert list(result) == []
    assert calls == []