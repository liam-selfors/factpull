# hotdocs-criterion: sha256:867a3b4d70e4a3f415e6b078f14e9bf4735ca7f7a5cbe4d978e9ade041503bf2
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    vtt = work / "sources" / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = work / "sources" / "a.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    zf = work / "sources" / "c.zip"
    zf.write_bytes(b"this is not a zip file")

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]

    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append((system, user, schema, args, kwargs))
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "links" in props:
            return {"links": []}
        return {"facts": [dict(item) for item in REPLY["facts"]]}

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert not (r / "gen").exists()