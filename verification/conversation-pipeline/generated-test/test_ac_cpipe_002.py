# hotdocs-criterion: sha256:7e52b5bbc2248e1ec95c154d7aeb1dadc8f9ea20af3367c7ce5d94b41e8f8bb4
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REPLY = {
    "facts": [
        {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
         "quote": "Fred owns the plan", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "x",
         "quote": "not there", "confidence": 0.9},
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
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    zp = src_dir / "c.zip"
    zp.write_bytes(b"this is not a zip file\n")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zp), media_type="application/zip"),
    ]


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": [dict(item) for item in REPLY["facts"]]}

    return stub, calls


def test_ac_cpipe_002_counts_without_and_with_model(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    sources = make_sources(tmp_path)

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

    stub2, calls2 = make_stub()
    result2 = conversation_pipeline.build_conversations(
        sources, model="m", call=stub2, repo_root=str(repo_root)
    )
    assert len(calls2) >= 1
    assert field(result2, "sources") == 1
    assert field(result2, "conversations") == 1
    assert field(result2, "messages") == 1
    assert field(result2, "facts") == 1
    assert field(result2, "rejected") == 1
    assert dict(field(result2, "rejected_by_reason")) == {"span_not_found": 1}