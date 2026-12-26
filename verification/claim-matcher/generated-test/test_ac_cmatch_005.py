# hotdocs-criterion: sha256:5ef521c6b92027e1944522960115a972d4a41b085e2eb7e5128b319e9c5fe148
import importlib.util
import os
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fact_ledger():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m0",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _value_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    return "string"


def _obs(fl, oid, run_id, source, attribute, value, quote):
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
            "source_id": source,
            "location": {"start": 0, "end": 5},
            "quote": quote,
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _ledger():
    fl = _fact_ledger()
    runs = [_run("ra", "a", "ha"), _run("rb", "b", "hb"), _run("rx", "a", "hx")]
    src = {"ra": "a", "rb": "b", "rx": "a"}
    rows = [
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
    observations = [_obs(fl, oid, rid, src[rid], attr, val, q) for (oid, rid, attr, val, q) in rows]
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _make_stub(reply):
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        record = {"model": model, "cache_dir": cache_dir}
        record.update(kwargs)
        calls.append(((system, prompt, schema), record))
        return reply

    return stub, calls


JUDGMENTS = {"judgments": [
    {"n": 1, "verdict": "same", "value": "plastic", "confidence": 0.9},
    {"n": 1, "verdict": "conflict", "value": "", "confidence": 0.9},
    {"n": 2, "verdict": "different", "value": "", "confidence": 0.8},
    {"n": 3, "verdict": "conflict", "value": "", "confidence": 0.6},
    {"n": 3, "verdict": "maybe", "value": "", "confidence": 0.9},
    {"n": 5, "verdict": "same", "value": "x", "confidence": 0.9},
]}

EXPECTED_PROMPT = (
    '1. decision "Case": material | "mostly plastic" ("mostly plastic", a); "Plastic" ("plastic case", b);\n'
    '2. decision "Case": colours | "1" ("one colour", a); "yellow" ("yellow", b);\n'
    '3. decision "Case": rubber | "true" ("r1", a); "false" ("r2", b);'
)


def test_judge_values_candidates_call_and_kept_judgments():
    ledger = _ledger()
    stub, calls = _make_stub(JUDGMENTS)
    result = claim_matcher.judge_values(ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[0] == claim_matcher.JUDGE_PROMPT
    assert args[1] == EXPECTED_PROMPT
    assert args[2] == claim_matcher.JUDGE_SCHEMA
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    assert result == {
        "attribute|decision|case|material": {"verdict": "same", "value": "plastic"},
        "attribute|decision|case|colours": {"verdict": "different", "value": None},
    }


def test_judge_values_reply_without_judgments_gives_empty():
    ledger = _ledger()
    stub, calls = _make_stub({"facts": []})
    result = claim_matcher.judge_values(ledger, {"a": "ha", "b": "hb"}, model="m1", call=stub, cache_dir="c")
    assert result == {}
    assert len(calls) == 1


def test_judge_values_no_model_does_not_call():
    ledger = _ledger()
    stub, calls = _make_stub(JUDGMENTS)
    result = claim_matcher.judge_values(ledger, {"a": "ha", "b": "hb"}, model=None, call=stub)
    assert result == {}
    assert calls == []


def test_verdicts_constant():
    assert claim_matcher.VERDICTS == ("same", "different", "conflict")