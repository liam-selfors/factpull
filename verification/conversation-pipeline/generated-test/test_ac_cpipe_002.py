# hotdocs-criterion: sha256:fd6f89205ed2e3fefcc1a346c1ef785332502fe87f68f9efba13fdf7dd2acd34
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def make_sources(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt = src_dir / "b.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
    csv = src_dir / "a.csv"
    csv.write_bytes(b"id,name\n1,Ada\n")
    zipf = src_dir / "c.zip"
    zipf.write_bytes(b"this is not a zip file\n")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zipf), media_type="application/zip"),
    ]


def make_stub():
    calls = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        calls.append((system, user, schema, model, cache_dir))
        return {"facts": [dict(item) for item in REPLY["facts"]]}

    return stub, calls


def test_ac_cpipe_002_no_model_no_call(tmp_path):
    sources = make_sources(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root)
    )

    assert calls == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}


def test_ac_cpipe_002_with_model_counts(tmp_path):
    sources = make_sources(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )

    assert len(calls) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    by_reason = field(result, "rejected_by_reason")
    assert dict(by_reason) == {"span_not_found": 1}
    assert list(by_reason.keys()) == ["span_not_found"]