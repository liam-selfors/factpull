# hotdocs-criterion: sha256:72c6a840b0c0a74be091a583e87776b8bcaae45c87f247ed753066c7fc1be0a3
"""AC-CMATCH-005: judge_values chooses candidates, calls the model once and keeps judgments."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _value_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    return "string"


def _build_ledger():
    fl = _fact_ledger()
    runs_spec = [("ra", "a", "ha"), ("rb", "b", "hb"), ("rx", "a", "hx")]
    run_source = {}
    runs = []
    for rid, source, chash in runs_spec:
        run_source[rid] = source
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
            "model": "m0",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": "d-" + rid,
            "started_at": "2026-01-01T00:00:00Z",
        })
    obs_spec = [
        ("y1", "ra", "material", "mostly plastic", "mostly plastic"),
        ("y2", "rb", "material", "Plastic", "plastic case"),
        ("y3", "ra", "material", "mostly plastic", "q2"),
        ("y4", "ra", "colours", 1, "one colour"),
        ("y5", "rb", "colours", "yellow", "yellow"),
        ("y6", "ra", "width", "3 cm", "w"),
        ("y7", "rb", "width", "3  CM", "w2"),
        ("y8", "rx", "height", "9 cm", "h"),
        ("y9", "ra", "height", "10 cm", "h2"),
        ("y10", "ra", "rubber", True, "r1"),
        ("y11", "rb", "rubber", False, "r2"),
    ]
    observations = []
    for oid, rid, attribute, value, quote in obs_spec:
        fact = {
            "kind": "attribute",
            "entity_type": "decision",
            "entity_name": "Case",
            "attribute": attribute,
            "value": value,
            "value_type": _value_type(value),
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": {
                "source_id": run_source[rid],
                "location": {"start": 0, "end": 5},
                "quote": quote,
                "confidence": 0.9,
            },
        }
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _stub(reply):
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return reply

    return stub, calls


def test_judge_values_candidates_prompt_and_judgments():
    ledger = _build_ledger()
    stub, calls = _stub({"judgments": [
        {"n": 1, "verdict": "same", "value": "plastic", "confidence": 0.9},
        {"n": 1, "verdict": "conflict", "value": "", "confidence": 0.9},
        {"n": 2, "verdict": "different", "value": "", "confidence": 0.8},
        {"n": 3, "verdict": "conflict", "value": "", "confidence": 0.6},
        {"n": 3, "verdict": "maybe", "value": "", "confidence": 0.9},
        {"n": 5, "verdict": "same", "value": "x", "confidence": 0.9},
    ]})
    result = claim_matcher.judge_values(
        ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")

    expected_prompt = (
        '1. decision "Case": material | "mostly plastic" ("mostly plastic", a); "Plastic" ("plastic case", b);\n'
        '2. decision "Case": colours | "1" ("one colour", a); "yellow" ("yellow", b);\n'
        '3. decision "Case": rubber | "true" ("r1", a); "false" ("r2", b);'
    )
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (claim_matcher.JUDGE_PROMPT, expected_prompt, claim_matcher.JUDGE_SCHEMA)
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    assert result == {
        "attribute|decision|case|material": {"verdict": "same", "value": "plastic"},
        "attribute|decision|case|colours": {"verdict": "different", "value": None},
    }


def test_judge_values_reply_without_judgments_gives_empty():
    ledger = _build_ledger()
    stub, calls = _stub({"facts": []})
    result = claim_matcher.judge_values(
        ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")
    assert result == {}
    assert len(calls) == 1


def test_judge_values_no_model_does_not_call():
    ledger = _build_ledger()
    stub, calls = _stub({"judgments": []})
    result = claim_matcher.judge_values(ledger, {"a": "ha", "b": "hb"}, model=None, call=stub)
    assert result == {}
    assert calls == []


def test_verdicts_constant():
    assert claim_matcher.VERDICTS == ("same", "different", "conflict")