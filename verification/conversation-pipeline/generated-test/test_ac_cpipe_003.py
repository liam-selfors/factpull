# hotdocs-criterion: sha256:0dccb83c354a9eb007f71fc0792884a4f9096a51f67680553a88692aba0ebb87
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    vtt_path = ws / "sources" / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = ws / "sources" / "a.csv"
    csv_path.write_text("id,name\n1,x\n", encoding="utf-8")
    zip_path = ws / "sources" / "c.zip"
    zip_path.write_bytes(b"this is not a zip file")

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append((system, user, schema, args, kwargs))
        required = schema.get("required", []) if isinstance(schema, dict) else []
        if "links" in required:
            return {"links": []}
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

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert len(calls) >= 1
    assert field(result, "facts") == 1