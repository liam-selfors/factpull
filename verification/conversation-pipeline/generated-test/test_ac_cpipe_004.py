# hotdocs-criterion: sha256:ae5839753874a6e6a5805d12f4c24c5e11188df43bf5a96353f52b6a7ab5ae15
import json
import os
import re
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT = {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
        "quote": "Fred owns the plan", "confidence": 0.9}


def make_source(tmp_path):
    src_dir = tmp_path / "ws" / "sources"
    src_dir.mkdir(parents=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT, encoding="utf-8")
    return types.SimpleNamespace(source_id="sources/b.vtt", path=str(path),
                                 media_type="text/vtt", content_hash="h")


def make_recording_stub(responses_fn):
    calls = []

    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return responses_fn(len(calls))

    return stub, calls


def test_ac_cpipe_004(tmp_path):
    source = make_source(tmp_path)

    # Scenario 1: two passes, both returning the fact, ledger and cache given.
    d = tmp_path / "d"
    d.mkdir()
    stub, calls = make_recording_stub(lambda n: {"facts": [dict(FACT)]})
    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, cache_dir=str(d / "llm"), passes=2,
        ledger_dir=str(d / "led"), now="2026-12-09T11:00:00Z")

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

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    for name in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert name in names, (name, names)

    pv = conversation_pipeline.prompt_version()
    runs_path = d / "led" / "runs.jsonl"
    lines = [ln for ln in runs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    runs = [json.loads(ln) for ln in lines]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    for r in runs:
        assert r["prompt_version"] == pv

    # Scenario 2: fact on first call only -> unstable.
    e = tmp_path / "e"
    e.mkdir()
    stub2, calls2 = make_recording_stub(
        lambda n: {"facts": [dict(FACT)]} if n == 1 else {"facts": []})
    result2 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub2, passes=2, ledger_dir=str(e / "led"),
        now="2026-12-09T11:00:00Z")
    assert field(result2, "facts") == 1
    ledger2 = field(result2, "ledger")
    assert ledger2 is not None
    assert field(ledger2, "open") == 1
    assert dict(field(ledger2, "open_by_kind")) == {"unstable": 1}

    # Scenario 3: no ledger_dir -> ledger is None.
    result3 = conversation_pipeline.build_conversations([source], model="m", call=stub2)
    assert field(result3, "ledger") is None

    # prompt_version: 12 lowercase hex chars, stable.
    v1 = conversation_pipeline.prompt_version()
    v2 = conversation_pipeline.prompt_version()
    assert isinstance(v1, str)
    assert re.fullmatch(r"[0-9a-f]{12}", v1)
    assert v1 == v2