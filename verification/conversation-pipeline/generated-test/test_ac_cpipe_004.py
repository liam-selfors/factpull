# hotdocs-criterion: sha256:995db94581cf100a9e22a85dfa5efbe12c10b9572fe28b691df53efaa60426b8
import copy
import json
import os
import re
import types

import conversation_pipeline


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT_REPLY = {
    "facts": [
        {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": "Prepare plan",
            "quote": "Fred owns the plan",
            "confidence": 0.9,
        }
    ]
}

NOW = "2026-12-09T11:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(tmp_path):
    src_dir = tmp_path / "src" / "sources"
    src_dir.mkdir(parents=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


def make_recording_stub(calls, first_only=False):
    def stub(system, user, schema, *args, **kwargs):
        calls.append({
            "system": system,
            "user": user,
            "schema": schema,
            "args": args,
            "kwargs": dict(kwargs),
        })
        if first_only and len(calls) > 1:
            return {"facts": []}
        return copy.deepcopy(FACT_REPLY)

    return stub


def test_ac_cpipe_004_two_passes_with_ledger(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    calls = []
    stub = make_recording_stub(calls)

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        passes=2,
        ledger_dir=str(d / "led"),
        now=NOW,
    )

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

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_ac_cpipe_004_unstable_second_pass(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()
    calls = []
    stub = make_recording_stub(calls, first_only=True)

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        passes=2,
        ledger_dir=str(e / "led"),
        now=NOW,
    )

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"unstable": 1}


def test_ac_cpipe_004_no_ledger_dir_gives_none(tmp_path):
    source = make_source(tmp_path)
    calls = []
    stub = make_recording_stub(calls)

    result = conversation_pipeline.build_conversations([source], model="m", call=stub)

    assert field(result, "ledger") is None


def test_ac_cpipe_004_prompt_version_stable_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second