# hotdocs-criterion: sha256:ba754c68ac7a434751e2f2739e26732c8d5d974c781c6255c48a80219431e8fc
import hashlib
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(source_id, path, media_type):
    return types.SimpleNamespace(source_id=source_id, path=path, media_type=media_type)


def test_ac_cpipe_008_audio_source_read_from_transcript_cache(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    sources_dir = tmp_path / "work" / "sources"
    sources_dir.mkdir(parents=True)
    audio_path = sources_dir / "m.ogg"
    audio_path.write_bytes(b"ogg")

    digest = hashlib.sha256(b"ogg").hexdigest()
    transcripts_dir = cache_dir / "transcripts"
    transcripts_dir.mkdir()
    cache_file = transcripts_dir / (digest + "-small.json")
    cache_file.write_text('[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8")

    source = make_source("sources/m.ogg", str(audio_path), "audio/ogg")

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
                }
            ]
        }

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(cache_dir), call=stub
    )

    # is_conversation_source is true for the source and the other audio media types
    assert conversation_pipeline.is_conversation_source(source) is True
    for media_type in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = make_source("sources/x", os.path.join(str(sources_dir), "x"), media_type)
        assert conversation_pipeline.is_conversation_source(other) is True, media_type

    # counts
    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    # the stub was called once, with the rendered transcript line in the user prompt
    assert len(calls) == 1
    user_prompt = calls[0][1]
    assert "[00:00:00.000] speaker: Fred owns the plan." in user_prompt

    # the "message" batch has one row with the expected message_id and start_seconds
    message_batches = [b for b in field(result, "batches") if field(b, "entity") == "message"]
    assert len(message_batches) == 1
    batch = message_batches[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = list(rows[0])
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"