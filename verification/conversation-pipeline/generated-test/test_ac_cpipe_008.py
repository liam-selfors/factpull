# hotdocs-criterion: sha256:d8224523bdcf71f1998573c782f952c273fd7d5608f109baa633702f2a529e38
import hashlib
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_read_from_transcript_cache(tmp_path):
    data = b"ogg"
    src_dir = tmp_path / "work" / "sources"
    src_dir.mkdir(parents=True)
    audio_path = src_dir / "m.ogg"
    audio_path.write_bytes(data)

    c = tmp_path / "cache"
    transcripts = c / "transcripts"
    transcripts.mkdir(parents=True)
    digest = hashlib.sha256(data).hexdigest()
    (transcripts / (digest + "-small.json")).write_text(
        '[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8"
    )

    source = types.SimpleNamespace(
        source_id="sources/m.ogg", path=str(audio_path), media_type="audio/ogg"
    )

    calls = []

    def stub(system, user, schema, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema, "kwargs": kwargs})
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
        [source], model="m", cache_dir=str(c), call=stub
    )

    assert conversation_pipeline.is_conversation_source(source) is True
    for media_type in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = types.SimpleNamespace(
            source_id="sources/x", path=os.path.join(str(tmp_path), "x"), media_type=media_type
        )
        assert conversation_pipeline.is_conversation_source(other) is True, media_type

    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert len(calls) == 1
    assert "[00:00:00.000] speaker: Fred owns the plan." in calls[0]["user"]

    batches = field(result, "batches")
    message_batches = [b for b in batches if field(b, "entity") == "message"]
    assert len(message_batches) == 1
    batch = message_batches[0]
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"