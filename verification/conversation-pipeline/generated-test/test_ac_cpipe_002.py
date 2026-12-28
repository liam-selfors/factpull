# hotdocs-criterion: sha256:2e52f653eb97c19dbf98a89b068c78bdbe02f6aa84d23f83ebd5a00c3f8de3fa
import json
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
    src = tmp_path / "sources"
    src.mkdir()
    vtt = src / "b.vtt"
    vtt.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n", encoding="utf-8")
    csv = src / "a.csv"
    csv.write_text("name,value\nx,1\n", encoding="utf-8")
    zp = src / "c.zip"
    zp.write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zp), media_type="application/zip"),
    ]


def make_stub(log_path):
    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"user": user, "model": model}) + "\n")
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "links" in props:
            return {"links": []}
        return json.loads(json.dumps(REPLY))
    return stub


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_no_model_makes_no_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    log_path = tmp_path / "calls.log"
    stub = make_stub(log_path)

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(tmp_path))

    assert read_log(log_path) == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}


def test_with_model_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    log_path = tmp_path / "calls.log"
    stub = make_stub(log_path)

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(tmp_path))

    assert len(read_log(log_path)) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}