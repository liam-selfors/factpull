# hotdocs-criterion: sha256:fc397fa407d547d1f9808b00a87435f388ce3d49aa2fee4507d113ae59fd9027
import types
from pathlib import Path

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

REPLY = {
    "facts": [
        {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
         "quote": "Fred owns the plan", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "x",
         "quote": "not there", "confidence": 0.9},
    ]
}


def make_sources(root):
    src = Path(root) / "sources"
    src.mkdir(parents=True, exist_ok=True)
    (src / "b.vtt").write_text(VTT, encoding="utf-8")
    (src / "a.csv").write_text("id,name\n1,Ada\n", encoding="utf-8")
    (src / "c.zip").write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(src / "b.vtt"), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(src / "a.csv"), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(src / "c.zip"), media_type="application/zip"),
    ]


def make_stub():
    calls = []

    def stub(system, user, schema, *, model, cache_dir=None):
        calls.append((system, user, schema, model, cache_dir))
        return {"facts": [dict(item) for item in REPLY["facts"]]}

    return stub, calls


def test_no_model_does_not_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()
    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(tmp_path)
    )
    assert calls == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0


def test_with_model_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    stub, calls = make_stub()
    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(tmp_path)
    )
    assert len(calls) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1