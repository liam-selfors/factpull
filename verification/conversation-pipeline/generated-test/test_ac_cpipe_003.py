# hotdocs-criterion: sha256:21339e7137addcb8acbfeb1296561e954a5d8ca2e744471a91cf2ef6b63e62ea
import copy
import os
import types

import conversation_pipeline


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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_003_dependencies_fall_back_to_tool_root(tmp_path):
    work = tmp_path / "work"
    src_dir = work / "sources"
    src_dir.mkdir(parents=True)

    vtt = src_dir / "b.vtt"
    vtt.write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n".encode("utf-8")
    )
    csv = src_dir / "a.csv"
    csv.write_bytes(b"id,name\n1,Ada\n")
    bad_zip = src_dir / "c.zip"
    bad_zip.write_bytes(b"this is not a zip file")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(
            source_id="sources/c.zip", path=str(bad_zip), media_type="application/zip"
        ),
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return copy.deepcopy(REPLY)

    r = tmp_path / "r"
    r.mkdir()
    assert os.listdir(str(r)) == []
    assert not os.path.isdir(os.path.join(str(r), "gen"))

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(r)
    )

    assert field(result, "facts") == 1
    assert len(calls) >= 1