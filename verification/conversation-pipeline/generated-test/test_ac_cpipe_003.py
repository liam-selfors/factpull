# hotdocs-criterion: sha256:6a53ed6f22e1dcaa86a20bc380f579afe5c8151f0844bba945b2b6ab79769b6e
import copy
import os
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

    vtt_path = work / "sources" / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = work / "sources" / "a.csv"
    csv_path.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = work / "sources" / "c.zip"
    zip_path.write_bytes(b"this is not a zip file\n")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip"),
    ]

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema, "kwargs": dict(kwargs)})
        return copy.deepcopy(REPLY)

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert type(result).__name__ == "ConvBuild"
    assert field(result, "facts") == 1
    assert len(calls) >= 1
    assert not os.path.exists(os.path.join(str(r), "gen"))