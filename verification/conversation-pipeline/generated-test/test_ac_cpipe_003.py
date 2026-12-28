# hotdocs-criterion: sha256:e553d21501cb092e92f0fddd7925b3a899e2a625718e3041443a6bfd144f4996
import os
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


def test_ac_cpipe_003_falls_back_to_tool_root(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    csv_path = src_dir / "a.csv"
    csv_path.write_bytes(b"id,name\n1,Ada\n")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file\n")

    r = tmp_path / "r"
    r.mkdir()
    assert os.listdir(str(r)) == []
    assert not (r / "gen").exists()

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    calls = []

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "links" in props:
            return {"links": []}
        return REPLY

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert all(c["model"] == "m" for c in calls)
    assert not (r / "gen").exists()