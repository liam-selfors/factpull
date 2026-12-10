# hotdocs-criterion: sha256:2258fb71c7ffbe469471d2e153a8f10576cfd66266f78e5aab7cc478c5dafbec
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_001_readers_skips_extract_and_model(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = src_dir / "a.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file at all\n")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip")
    sources = [b, a, c]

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

    # Then: is_conversation_source
    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    build = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    # And: skipped
    skipped = [list(entry) for entry in field(build, "skipped")]
    assert len(skipped) == 1
    assert skipped[0][0] == "sources/c.zip"
    assert isinstance(skipped[0][1], str)
    assert "not a Slack export" in skipped[0][1]

    # And: the stub was called exactly once (link_supersedes makes no call)
    assert len(calls) == 1

    # And: the "fact" batch has one row whose message_id is "sources/b.vtt#1"
    batches = field(build, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    columns = list(field(fact_batch, "columns"))
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    assert "message_id" in columns
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    # And: the model's entity type names include conversation, message, action_item
    model = field(build, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names