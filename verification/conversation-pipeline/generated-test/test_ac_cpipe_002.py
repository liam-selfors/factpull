# hotdocs-criterion: sha256:4544b168b38515b4d596d60967cb44d316b9762bc84ab7326aea96ca6444dc58
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_sources(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt = src_dir / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = src_dir / "a.csv"
    csv.write_text("id,name\n1,x\n", encoding="utf-8")
    zp = src_dir / "c.zip"
    zp.write_bytes(b"this is not a zip file at all")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zp), media_type="application/zip"),
    ]


def _make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {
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

    return stub, calls


def test_no_model_does_not_call_and_counts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources = _make_sources(tmp_path)
    stub, calls = _make_stub()

    result = conversation_pipeline.build_conversations(sources, model=None, call=stub)

    assert calls == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}


def test_with_model_counts_facts_and_rejections(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources = _make_sources(tmp_path)
    stub, calls = _make_stub()

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    assert len(calls) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}