# hotdocs-criterion: sha256:bc6c8fc3b16632084bf1e3c3faf95de4db43cf57296778aee055a09266e94810
import json
import os
import re
import types

import conversation_pipeline


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT = {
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
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    path = src_dir / "b.vtt"
    path.write_text(VTT, encoding="utf-8")
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


class RecordingStub:
    def __init__(self, replies_after_first=None):
        self.calls = []
        self.replies_after_first = replies_after_first

    def __call__(self, *args, **kwargs):
        self.calls.append((args, dict(kwargs)))
        if self.replies_after_first is not None and len(self.calls) > 1:
            return json.loads(json.dumps(self.replies_after_first))
        return {"facts": [dict(FACT)]}


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_two_passes_with_ledger(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    assert list(d.iterdir()) == []

    stub = RecordingStub()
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
    assert [kw.get("cache_dir") for _, kw in stub.calls] == [
        str(d / "llm"),
        os.path.join(str(d / "llm"), "pass-2"),
    ]

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    names = entity_type_names(field(result, "model"))
    for name in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert name in names, (name, names)

    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(run["pass_no"] for run in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for run in runs:
        assert run["prompt_version"] == pv


def test_unstable_fact_opens_discrepancy(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()
    assert list(e.iterdir()) == []

    stub = RecordingStub(replies_after_first={"facts": []})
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


def test_no_ledger_dir_gives_no_ledger(tmp_path):
    source = make_source(tmp_path)
    stub = RecordingStub()
    result = conversation_pipeline.build_conversations([source], model="m", call=stub)
    assert field(result, "ledger") is None


def test_prompt_version_is_stable_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()
    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert first == second