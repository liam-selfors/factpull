# hotdocs-criterion: sha256:07b551b87bda2b9ed8dc14d24d0b3828ccb78112a3177015667d6818703254e3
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


def _dep_path(slug, module_name):
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _fact_ledger():
    path = _dep_path("fact-ledger", "fact_ledger")
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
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


def _entity(entity_type, name, source_id, quote):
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
        "evidence": _evidence(source_id, quote),
    }


def _attribute(entity_type, name, attribute, value, source_id, quote):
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
        "evidence": _evidence(source_id, quote),
    }


def _build_ledger():
    fl = _fact_ledger()
    runs = [_run("ra", "a", "ha"), _run("rb", "b", "hb"), _run("rx", "a", "hx")]
    specs = [
        ("x1", "ra", _entity("action_item", "Reallocate to Llodra", "a", "reallocate to me")),
        ("x2", "rb", _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b",
                                "to Jeff Ader after all")),
        ("x3", "rb", _entity("person", "Jeff Ader", "b", "Jeff")),
        ("x4", "rx", _entity("risk", "Old", "a", "q")),
        ("x5", "ra", _entity("risk", "Late", "a", "late")),
        ("x6", "rb", _entity("decision", "Ship", "b", "ship")),
    ]
    observations = []
    for obs_id, run_id, fact in specs:
        observations.append({
            "observation_id": obs_id,
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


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


def _make_stub(calls):
    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"pairs": [dict(p) for p in REPLY["pairs"]]}
    return stub


def test_ac_cmatch_004_find_contradictions():
    ledger = _build_ledger()
    calls = []
    stub = _make_stub(calls)

    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")

    expected_prompt = (
        "1. action_item \"Reallocate to Llodra\" | \"reallocate to me\" | a\n"
        "2. decision \"Deal allocation\": owner = Jeff Ader | \"to Jeff Ader after all\" | b\n"
        "3. risk \"Late\" | \"late\" | a\n"
        "4. decision \"Ship\" | \"ship\" | b"
    )
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 3
    assert args[0] == claim_matcher.CONTRA_PROMPT
    assert args[1] == expected_prompt
    assert args[2] == claim_matcher.CONTRA_SCHEMA
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    assert result == [
        ["attribute|decision|deal allocation|owner", "entity|action_item|reallocate to llodra"],
        ["entity|risk|late", "entity|decision|ship"],
    ]


def test_ac_cmatch_004_no_model_no_call():
    ledger = _build_ledger()
    calls = []
    stub = _make_stub(calls)

    result = claim_matcher.find_contradictions(
        ledger, {"a": "ha", "b": "hb"}, model=None, call=stub)

    assert result == []
    assert calls == []