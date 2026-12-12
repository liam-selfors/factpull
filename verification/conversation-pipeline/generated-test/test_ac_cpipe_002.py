# hotdocs-criterion: sha256:2bab5cce5ccee183e69391d63e3b69fe762e4fd6497edeed3a8b40e9812c7b8c
import copy
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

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
    vtt.write_text(VTT_TEXT, encoding="utf-8")
    csv = src_dir / "a.csv"
    csv.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]


def make_stub():
    calls = []

    def stub(system, user, schema, *args, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "model": model, "cache_dir": cache_dir})
        return copy.deepcopy(STUB_REPLY)

    return stub, calls


def test_no_model_does_not_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(sources, model=None, call=stub)

    assert calls == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}


def test_with_model_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    assert len(calls) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}