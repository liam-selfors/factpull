# hotdocs-criterion: sha256:7532590dbaa1a3d12e48aede889292d341be39910779badc73cfa151ec14a9c6
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


STUB_REPLY = {
    "facts": [
        {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
         "quote": "Fred owns the plan", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "x",
         "quote": "not there", "confidence": 0.9},
    ]
}


def make_stub():
    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append((system, user, schema, args, kwargs))
        return {"facts": [dict(item) for item in STUB_REPLY["facts"]]}

    return stub, calls


def make_sources(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt = src_dir / "b.vtt"
    vtt.write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n".encode("utf-8")
    )
    csv = src_dir / "a.csv"
    csv.write_bytes("id,name\n1,Ada\n".encode("utf-8"))
    zp = src_dir / "c.zip"
    zp.write_bytes(b"this is not a zip file at all\n")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zp), media_type="application/zip"),
    ]


def test_ac_cpipe_002_no_model_no_call(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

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
    stub, calls = make_stub()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )

    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}