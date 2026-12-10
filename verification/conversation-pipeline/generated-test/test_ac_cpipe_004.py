# hotdocs-criterion: sha256:05b7a1ac24b54f115171dab6467f3b330aebe394d29941f16193b3a3781042a1
import copy
import json
import os
import re
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FACT_ITEM = {
    "kind": "entity",
    "entity_type": "action_item",
    "entity_name": "Prepare plan",
    "quote": "Fred owns the plan",
    "confidence": 0.9,
}

VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"


def make_source(tmp_path):
    src_dir = tmp_path / "srcfiles" / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT_TEXT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


def make_recording_stub(responses_after_first=None):
    calls = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        if responses_after_first is not None and len(calls) > 1:
            return copy.deepcopy(responses_after_first)
        return {"facts": [copy.deepcopy(FACT_ITEM)]}

    return stub, calls


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_two_passes_with_ledger(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    stub, calls = make_recording_stub()

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, cache_dir=str(d / "llm"), passes=2,
        ledger_dir=str(d / "led"), now="2026-12-09T11:00:00Z")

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
    for name in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert name in names

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_unstable_second_pass(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()
    stub, calls = make_recording_stub(responses_after_first={"facts": []})

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=2, ledger_dir=str(e / "led"),
        now="2026-12-09T11:00:00Z")

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"unstable": 1}


def test_no_ledger_dir_gives_none(tmp_path):
    source = make_source(tmp_path)
    stub, calls = make_recording_stub()

    result = conversation_pipeline.build_conversations([source], model="m", call=stub)

    assert field(result, "ledger") is None


def test_prompt_version_format_and_stable():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second