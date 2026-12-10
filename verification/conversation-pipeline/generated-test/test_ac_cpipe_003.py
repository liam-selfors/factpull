# hotdocs-criterion: sha256:5e91019cb22217f9e6f2d4ecb4ca6607025fc05662167fbb2cd191abe88184ad
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    workspace = tmp_path / "ws"
    src_dir = workspace / "sources"
    src_dir.mkdir(parents=True)

    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = src_dir / "a.csv"
    csv_path.write_text("id,name\n1,x\n", encoding="utf-8")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, *args, **kwargs):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(repr(user) + "\n")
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
    assert not (r / "gen").exists()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1

    assert os.path.exists(str(log_path))
    with open(str(log_path), encoding="utf-8") as fh:
        lines = [line for line in fh.read().splitlines() if line.strip()]
    assert len(lines) >= 1