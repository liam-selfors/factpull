# hotdocs-criterion: sha256:7925e435b1e1f76b1f9c03c61db1cb36222561d6dd319f9486281b8a8a857cab
import copy
import json
import os
import re
import tempfile
import types
from pathlib import Path

import conversation_pipeline


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT_REPLY = {"facts": [{"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
                         "quote": "Fred owns the plan", "confidence": 0.9}]}

NOW = "2026-12-09T11:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source():
    src_dir = Path(tempfile.mkdtemp())
    path = src_dir / "b.vtt"
    path.write_text(VTT, encoding="utf-8")
    return types.SimpleNamespace(source_id="sources/b.vtt", path=str(path),
                                 media_type="text/vtt", content_hash="h")


def make_recording_stub(first_only=False):
    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "args": args, "kwargs": dict(kwargs)})
        if first_only and len(calls) > 1:
            return {"facts": []}
        return copy.deepcopy(FACT_REPLY)

    return stub, calls


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_ac_cpipe_004_two_passes_with_ledger():
    source = make_source()
    d = Path(tempfile.mkdtemp())
    stub, calls = make_recording_stub()

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, cache_dir=str(d / "llm"), passes=2,
        ledger_dir=str(d / "led"), now=NOW)

    assert len(calls) == 2
    assert calls[0]["kwargs"].get("cache_dir") == str(d / "llm")
    assert calls[1]["kwargs"].get("cache_dir") == os.path.join(str(d / "llm"), "pass-2")

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    names = entity_type_names(field(result, "model"))
    for name in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert name in names

    runs_path = d / "led" / "runs.jsonl"
    lines = [ln for ln in runs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    runs = [json.loads(ln) for ln in lines]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_ac_cpipe_004_unstable_when_second_pass_differs():
    source = make_source()
    e = Path(tempfile.mkdtemp())
    stub, calls = make_recording_stub(first_only=True)

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=2, ledger_dir=str(e / "led"), now=NOW)

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"unstable": 1}


def test_ac_cpipe_004_no_ledger_dir_gives_no_ledger():
    source = make_source()
    stub, calls = make_recording_stub()

    result = conversation_pipeline.build_conversations([source], model="m", call=stub)

    assert field(result, "ledger") is None


def test_ac_cpipe_004_prompt_version_is_stable_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second