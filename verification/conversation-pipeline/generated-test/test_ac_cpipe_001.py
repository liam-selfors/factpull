# hotdocs-criterion: sha256:b63a6a87ce6f75de3d537203c4251df789487123dd66eaa0582e6a80d550736a
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_001_build_conversations_reads_skips_extracts_and_models(tmp_path):
    sources_dir = tmp_path / "work" / "sources"
    sources_dir.mkdir(parents=True)

    vtt_path = sources_dir / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = sources_dir / "a.csv"
    csv_path.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = sources_dir / "c.zip"
    zip_path.write_bytes(b"this is definitely not a zip archive\n")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip")
    sources = [b, a, c]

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

    # An empty repo_root has no gen/ directory, so every dependency is
    # loaded from the tool root's real copy.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    build = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )

    skipped = [list(entry) for entry in field(build, "skipped")]
    assert len(skipped) == 1
    assert skipped[0][0] == "sources/c.zip"
    assert "not a Slack export" in skipped[0][1]

    assert len(calls) == 1

    batches = field(build, "batches")
    fact_batches = [batch for batch in batches if field(batch, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    columns = list(field(fact_batch, "columns"))
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    model = field(build, "model")
    names = [field(entity_type, "name") for entity_type in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names