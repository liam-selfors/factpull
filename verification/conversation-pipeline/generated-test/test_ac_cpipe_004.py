# hotdocs-criterion: sha256:524f8ffcbcea995454023dcb613c58c304c9d93a42588b5a5c71cb8bb010708b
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

NOW = "2026-12-09T11:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(tmp_path):
    src_dir = tmp_path / "srcfiles" / "sources"
    src_dir.mkdir(parents=True)
    path = src_dir / "b.vtt"
    path.write_text(VTT_TEXT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


class RecordingStub:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.replies(len(self.calls))


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_passes_and_ledger_with_cache_dir(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    assert list(d.iterdir()) == []

    stub = RecordingStub(lambda n: {"facts": [dict(FACT_ITEM)]})

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        passes=2,
        ledger_dir=str(d / "led"),
        now=NOW,
    )

    assert len(stub.calls) == 2
    assert stub.calls[0][1].get("cache_dir") == str(d / "llm")
    assert stub.calls[1][1].get("cache_dir") == os.path.join(str(d / "llm"), "pass-2")

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    names = entity_type_names(field(result, "model"))
    for expected in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert expected in names, (expected, names)

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert [r["pass_no"] for r in runs] == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_unstable_fact_and_no_ledger(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()
    assert list(e.iterdir()) == []

    stub = RecordingStub(
        lambda n: {"facts": [dict(FACT_ITEM)]} if n == 1 else {"facts": []}
    )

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

    result2 = conversation_pipeline.build_conversations([source], model="m", call=stub)
    assert field(result2, "ledger") is None


def test_prompt_version_is_stable_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second