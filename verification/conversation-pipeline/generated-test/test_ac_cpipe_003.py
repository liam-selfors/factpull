# hotdocs-criterion: sha256:59c6a892201bb542ce030baa07e8af1030c05936d9ae384676c5bbe0b28005bd
import json
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    src_dir = tmp_path / "work"
    (src_dir / "sources").mkdir(parents=True)

    vtt_path = src_dir / "sources" / "b.vtt"
    vtt_path.write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n".encode("utf-8")
    )
    csv_path = src_dir / "sources" / "a.csv"
    csv_path.write_bytes(b"id,name\n1,Ada\n")
    zip_path = src_dir / "sources" / "c.zip"
    zip_path.write_bytes(b"this is not a zip file at all\n")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    log_path = tmp_path / "calls.log"

    reply = {
        "facts": [
            {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
             "quote": "Fred owns the plan", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "not there", "confidence": 0.9},
        ]
    }

    def stub(system, user, schema, *args, **kwargs):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"user": user}) + "\n")
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "links" in props:
            return {"links": []}
        return json.loads(json.dumps(reply))

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1

    assert log_path.exists()
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= 1