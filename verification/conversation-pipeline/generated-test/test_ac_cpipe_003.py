# hotdocs-criterion: sha256:241bd45856650cb5db94699e6c80600a3f514c33b31abd777d14b85a28707635
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    vtt_path = work / "sources" / "b.vtt"
    vtt_path.write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n".encode("utf-8")
    )
    csv_path = work / "sources" / "a.csv"
    csv_path.write_bytes(b"id,name\n1,x\n")
    zip_path = work / "sources" / "c.zip"
    zip_path.write_bytes(b"this is not a zip file")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    calls = []

    def stub(system, user, schema, **kwargs):
        calls.append((system, user, schema, kwargs))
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
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1
    assert len(calls) >= 1
    skipped_ids = [entry[0] for entry in field(result, "skipped")]
    assert "sources/c.zip" in skipped_ids