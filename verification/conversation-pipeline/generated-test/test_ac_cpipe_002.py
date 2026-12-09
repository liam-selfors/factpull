# hotdocs-criterion: sha256:b79d77333fbdb2bffff6dff7524a4667de161f91f6e040b355d521f755bbd206
import json
import types
from pathlib import Path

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
    src_dir = tmp_path / "work" / "sources"
    src_dir.mkdir(parents=True)
    b = src_dir / "b.vtt"
    b.write_text(VTT_TEXT, encoding="utf-8")
    a = src_dir / "a.csv"
    a.write_text("id,name\n1,Ada\n", encoding="utf-8")
    c = src_dir / "c.zip"
    c.write_bytes(b"this is not a zip file\n")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(b), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(a), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(c), media_type="application/zip"),
    ]


def make_stub(log_path):
    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "user": user}) + "\n")
        return json.loads(json.dumps(STUB_REPLY))

    return stub


def read_log(log_path):
    if not Path(log_path).exists():
        return []
    return [line for line in Path(log_path).read_text(encoding="utf-8").splitlines() if line.strip()]


def test_no_model_does_not_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    log_path = tmp_path / "calls.log"
    stub = make_stub(str(log_path))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root)
    )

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
    stub = make_stub(str(log_path))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )

    assert len(read_log(log_path)) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1
    assert dict(field(result, "rejected_by_reason")) == {"span_not_found": 1}