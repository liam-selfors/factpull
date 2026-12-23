# hotdocs-criterion: sha256:54eb1c47d7f596a0babb6d166f0a57b07ea90efe66fd2421a0719d954e17fe51
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    workspace = tmp_path / "w"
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

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []

    calls = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        required = schema.get("required", []) if isinstance(schema, dict) else []
        if "links" in required:
            return {"links": []}
        return {"facts": [
            {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
             "quote": "Fred owns the plan", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "not there", "confidence": 0.9},
        ]}

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert all(c["model"] == "m" for c in calls)

    skipped = field(result, "skipped")
    skipped_ids = [list(s)[0] for s in skipped]
    assert skipped_ids == ["sources/c.zip"]