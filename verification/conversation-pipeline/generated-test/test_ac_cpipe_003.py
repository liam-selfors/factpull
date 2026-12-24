# hotdocs-criterion: sha256:f61db36f39abe24976aa140974daa850611608d54c8d416374c691889516a06c
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"


def test_ac_cpipe_003_falls_back_to_tool_root_without_gen(tmp_path):
    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)

    vtt_path = sources_dir / "b.vtt"
    vtt_path.write_text(VTT_TEXT, encoding="utf-8")
    csv_path = sources_dir / "a.csv"
    csv_path.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = sources_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file at all\n")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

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

    r = tmp_path / "r"
    r.mkdir()
    assert os.listdir(str(r)) == []
    assert not (r / "gen").exists()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert not (r / "gen").exists()