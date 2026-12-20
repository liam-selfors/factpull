# hotdocs-criterion: sha256:5a800e015a41f0b94407a4b0e06cf7b8bd6001198998f45818402d666afc8455
"""AC-CPIPE-002: build_conversations does not call the model when model is None,
and counts sources, conversations, messages, facts and rejections as stated."""

import copy
import types

import conversation_pipeline


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

REPLY = {
    "facts": [
        {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": "Prepare plan",
            "quote": "Fred owns the plan",
            "confidence": 0.9,
        },
        {
            "kind": "entity",
            "entity_type": "risk",
            "entity_name": "x",
            "quote": "not there",
            "confidence": 0.9,
        },
    ]
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_sources(tmp_path):
    workspace = tmp_path / "workspace"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)

    vtt_path = sources_dir / "b.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    csv_path = sources_dir / "a.csv"
    csv_path.write_bytes(b"name,owner\nplan,Fred\n")

    zip_path = sources_dir / "c.zip"
    zip_path.write_bytes(b"this is definitely not a zip file\n")

    return [
        types.SimpleNamespace(
            source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"
        ),
        types.SimpleNamespace(
            source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"
        ),
        types.SimpleNamespace(
            source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"
        ),
    ]


def make_repo_root(tmp_path):
    # A fresh, empty repo root: it has no gen/ directory, so every dependency
    # is loaded from the tool's own copy.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    return str(repo_root)


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return copy.deepcopy(REPLY)

    return stub, calls


def assert_counts(result, *, sources, conversations, messages, facts, rejected, by_reason):
    assert field(result, "sources") == sources
    assert field(result, "conversations") == conversations
    assert field(result, "messages") == messages
    assert field(result, "facts") == facts
    assert field(result, "rejected") == rejected
    assert dict(field(result, "rejected_by_reason")) == by_reason


def test_model_none_does_not_call_model_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    repo_root = make_repo_root(tmp_path)
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=repo_root
    )

    assert calls == []
    assert_counts(
        result,
        sources=1,
        conversations=1,
        messages=1,
        facts=0,
        rejected=0,
        by_reason={},
    )


def test_model_given_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    repo_root = make_repo_root(tmp_path)
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=repo_root
    )

    assert_counts(
        result,
        sources=1,
        conversations=1,
        messages=1,
        facts=1,
        rejected=1,
        by_reason={"span_not_found": 1},
    )