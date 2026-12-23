# hotdocs-criterion: sha256:c6451e53130e3c19131272d1200e6d02d09df47b0097b2c63633501a8bf649f1
import json
import os
import re
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT = {
    "kind": "entity",
    "entity_type": "action_item",
    "entity_name": "Prepare plan",
    "quote": "Fred owns the plan",
    "confidence": 0.9,
}

NOW = "2026-12-09T11:00:00Z"


def make_source(tmp_path):
    src_dir = tmp_path / "srcfiles"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT_TEXT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


def make_recording_stub(responses_fn):
    calls = []

    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": dict(kwargs)})
        return responses_fn(len(calls))

    return stub, calls


def test_ac_cpipe_004_passes_and_ledger(tmp_path):
    source = make_source(tmp_path)

    # Scenario 1: two passes with ledger and cache_dir
    d = tmp_path / "d"
    d.mkdir()
    stub, calls = make_recording_stub(
        lambda n: {"facts": [dict(FACT)]}
    )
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
    cache_dirs = [c["kwargs"].get("cache_dir") for c in calls]
    assert cache_dirs == [str(d / "llm"), os.path.join(str(d / "llm"), "pass-2")]

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    for expected in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert expected in names

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv

    # Scenario 2: unstable fact across passes, no cache_dir
    e = tmp_path / "e"
    e.mkdir()
    stub2, calls2 = make_recording_stub(
        lambda n: {"facts": [dict(FACT)]} if n == 1 else {"facts": []}
    )
    result2 = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub2,
        passes=2,
        ledger_dir=str(e / "led"),
        now=NOW,
    )
    assert field(result2, "facts") == 1
    ledger2 = field(result2, "ledger")
    assert ledger2 is not None
    assert field(ledger2, "open") == 1
    assert dict(field(ledger2, "open_by_kind")) == {"unstable": 1}

    # Scenario 3: no ledger_dir gives ledger None
    result3 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub2
    )
    assert field(result3, "ledger") is None


def test_ac_cpipe_004_prompt_version():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second