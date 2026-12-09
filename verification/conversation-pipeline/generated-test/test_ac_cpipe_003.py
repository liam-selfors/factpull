# hotdocs-criterion: sha256:014c117d42b5e005ebee5df5d3ce4ba532bf88cb2a088b11c1a492eb3e39c758
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_dependencies_load_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    vtt = data / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = data / "a.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    zf = data / "c.zip"
    zf.write_bytes(b"this is not a zip file")

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(repr(kwargs.get("model")) + "\n")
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

    assert field(result, "facts") == 1

    assert log_path.is_file()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 1
    assert all(line == repr("m") for line in lines)

    skipped = field(result, "skipped")
    assert [list(entry)[0] for entry in skipped] == ["sources/c.zip"]