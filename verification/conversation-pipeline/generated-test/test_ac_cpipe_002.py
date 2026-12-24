# hotdocs-criterion: sha256:c7c28ed9009596a23e440e0e2b515f1b2039bb21775706a02d493ac9087c1e56
import copy
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


STUB_REPLY = {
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


def make_sources(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt = src_dir / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = src_dir / "a.csv"
    csv.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zf = src_dir / "c.zip"
    zf.write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return copy.deepcopy(STUB_REPLY)

    return stub, calls


def assert_counts(result, sources, conversations, messages, facts, rejected, by_reason):
    assert field(result, "sources") == sources
    assert field(result, "conversations") == conversations
    assert field(result, "messages") == messages
    assert field(result, "facts") == facts
    assert field(result, "rejected") == rejected
    assert dict(field(result, "rejected_by_reason")) == by_reason


def test_no_model_makes_no_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root)
    )
    assert calls == []
    assert_counts(result, 1, 1, 1, 0, 0, {})


def test_with_model_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )
    assert len(calls) >= 1
    assert_counts(result, 1, 1, 1, 1, 1, {"span_not_found": 1})