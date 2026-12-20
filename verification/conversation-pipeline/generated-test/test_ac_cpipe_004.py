# hotdocs-criterion: sha256:33c0a5ebe3c49571ac3dfd4a43255dbcc204ea94a20568ffd5632793f267e6e7
import copy
import json
import os
import re
import types

import conversation_pipeline


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"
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


def make_source(base):
    src_dir = base / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "b.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))
    return types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(path),
        media_type="text/vtt",
        content_hash="h",
    )


def make_stub(replies):
    """A stub call recording its arguments.

    `replies` is a list of replies; the last one is repeated once the list
    is exhausted.
    """
    calls = []

    def stub(*args, **kwargs):
        calls.append({"args": args, "kwargs": dict(kwargs)})
        index = min(len(calls) - 1, len(replies) - 1)
        return copy.deepcopy(replies[index])

    return stub, calls


def entity_type_names(model):
    return [field(entity_type, "name") for entity_type in field(model, "entity_types")]


def test_two_passes_recorded_in_ledger(tmp_path):
    source = make_source(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    stub, calls = make_stub([FACT_REPLY])

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        passes=2,
        ledger_dir=str(d / "led"),
        now=NOW,
    )

    # The stub was called twice, with the pass cache directories in order.
    assert len(calls) == 2
    assert calls[0]["kwargs"].get("cache_dir") == str(d / "llm")
    assert calls[1]["kwargs"].get("cache_dir") == os.path.join(str(d / "llm"), "pass-2")

    # Counts.
    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    # The model holds the conversation tables, the typed table and the ledger tables.
    names = entity_type_names(field(result, "model"))
    for expected in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert expected in names

    # The ledger's runs file holds the two passes.
    runs_path = d / "led" / "runs.jsonl"
    assert runs_path.is_file()
    lines = [line for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [json.loads(line) for line in lines]
    assert len(runs) == 2
    assert sorted(run["pass_no"] for run in runs) == [1, 2]
    expected_version = conversation_pipeline.prompt_version()
    for run in runs:
        assert run["prompt_version"] == expected_version


def test_fact_missing_from_second_pass_is_unstable(tmp_path):
    source = make_source(tmp_path)
    e = tmp_path / "e"
    e.mkdir()
    stub, calls = make_stub([FACT_REPLY, {"facts": []}])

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


def test_no_ledger_dir_gives_no_ledger(tmp_path):
    source = make_source(tmp_path)
    stub, calls = make_stub([FACT_REPLY])

    result = conversation_pipeline.build_conversations([source], model="m", call=stub)

    assert field(result, "ledger") is None


def test_prompt_version_is_stable_12_hex():
    first = conversation_pipeline.prompt_version()
    second = conversation_pipeline.prompt_version()

    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{12}", first) is not None
    assert first == second