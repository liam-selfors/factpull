# hotdocs-criterion: sha256:3ee2e4357eb27fca8941ceeb39a32b6314c5dfc9d64f788605a381bf4ab0150c
import copy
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


def _make_sources(tmp_path):
    src_dir = tmp_path / "work" / "sources"
    src_dir.mkdir(parents=True)
    vtt = src_dir / "b.vtt"
    vtt.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
                   encoding="utf-8")
    csv = src_dir / "a.csv"
    csv.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zf = src_dir / "c.zip"
    zf.write_bytes(b"this is not a zip file\n")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]


def _make_stub():
    calls = []

    def stub(system, user, schema, *args, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return copy.deepcopy(REPLY)

    return stub, calls


def test_ac_cpipe_002_no_model_makes_no_call_and_counts(tmp_path):
    sources = _make_sources(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    stub, calls = _make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root))

    assert calls == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}


def test_ac_cpipe_002_with_model_counts_facts_and_rejections(tmp_path):
    sources = _make_sources(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    stub, calls = _make_stub()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root))

    assert len(calls) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}