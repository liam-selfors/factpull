# hotdocs-criterion: sha256:eeaf0e1aa0810144c3f1f828d4fc7308e0d9a4e2b389d875dda0ec79cee39270
import types
from pathlib import Path

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "sources").mkdir(parents=True)
    vtt_path = workspace / "sources" / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = workspace / "sources" / "a.csv"
    csv_path.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = workspace / "sources" / "c.zip"
    zip_path.write_bytes(b"this is not a zip file\n")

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

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return {"facts": [
            {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
             "quote": "Fred owns the plan", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "not there", "confidence": 0.9},
        ]}

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert all(c["model"] == "m" for c in calls)
    # The temporary repo root was not populated with a gen directory.
    assert not (Path(r) / "gen").exists()