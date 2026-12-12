# hotdocs-criterion: sha256:e87bc2fb5a73d4fa08315e80c6ed3a5a86ae89ac49154b5392fd078d9b71d648
import json
import os
import re
import types

import conversation_pipeline


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT_ITEM = {
    "kind": "entity",
    "entity_type": "action_item",
    "entity_name": "Prepare plan",
    "quote": "Fred owns the plan",
    "confidence": 0.9,
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(base):
    src_dir = base / "srcfiles" / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT_TEXT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


def make_recording_stub(responses):
    calls = []

    def stub(*args, **kwargs):
        if "cache_dir" in kwargs:
            cache_dir = kwargs["cache_dir"]
        elif len(args) > 4:
            cache_dir = args[4]
        else:
            cache_dir = None
        calls.append({"args": args, "kwargs": kwargs, "cache_dir": cache_dir})
        index = len(calls) - 1
        if callable(responses):
            return responses(index)
        return json.loads(json.dumps(responses))

    return stub, calls


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_two_passes_with_ledger(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    stub, calls = make_recording_stub({"facts": [dict(FACT_ITEM)]})

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        passes=2,
        ledger_dir=str(d / "led"),
        now="2026-12-09T11:00:00Z",
    )

    assert len(calls) == 2
    assert calls[0]["cache_dir"] == str(d / "llm")
    assert calls[1]["cache_dir"] == os.path.join(str(d / "llm"), "pass-2")

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    names = entity_type_names(field(result, "model"))
    for expected in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert expected in names

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    lines = [ln for ln in runs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    runs = [json.loads(ln) for ln in lines]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_unstable_fact_opens_discrepancy(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()

    def responses(index):
        if index == 0:
            return {"facts": [dict(FACT_ITEM)]}
        return {"facts": []}

    stub, calls = make_recording_stub(responses)

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        passes=2,
        ledger_dir=str(e / "led"),
        now="2026-12-09T11:00:00Z",
    )

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"unstable": 1}


def test_no_ledger_dir_gives_no_ledger(tmp_path):
    source = make_source(tmp_path)
    stub, calls = make_recording_stub({"facts": [dict(FACT_ITEM)]})

    result = conversation_pipeline.build_conversations([source], model="m", call=stub)

    assert field(result, "ledger") is None


def test_prompt_version_is_stable_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second