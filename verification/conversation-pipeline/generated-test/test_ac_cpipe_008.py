# hotdocs-criterion: sha256:d8224523bdcf71f1998573c782f952c273fd7d5608f109baa633702f2a529e38
import hashlib
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_from_cached_transcript(tmp_path):
    c = tmp_path / "cache"
    c.mkdir()
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    audio_path = work / "sources" / "m.ogg"
    audio_bytes = b"ogg"
    audio_path.write_bytes(audio_bytes)

    digest = hashlib.sha256(audio_bytes).hexdigest()
    transcripts = c / "transcripts"
    transcripts.mkdir()
    (transcripts / (digest + "-small.json")).write_text(
        '[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8"
    )

    source = types.SimpleNamespace(
        source_id="sources/m.ogg", path=str(audio_path), media_type="audio/ogg"
    )

    calls = []
    reply = {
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

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": [dict(f) for f in reply["facts"]]}

    # Then: is_conversation_source true for the source and other audio types
    assert conversation_pipeline.is_conversation_source(source) is True
    for media_type in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = types.SimpleNamespace(
            source_id="sources/x", path=str(audio_path), media_type=media_type
        )
        assert conversation_pipeline.is_conversation_source(other) is True, media_type

    build = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(c), call=stub
    )

    assert field(build, "skipped") == []
    assert field(build, "conversations") == 1
    assert field(build, "messages") == 1
    assert field(build, "facts") == 1

    # The stub was called once, with the expected user prompt line
    assert len(calls) == 1
    args, kwargs = calls[0]
    if len(args) >= 2:
        user = args[1]
    else:
        user = kwargs.get("user_prompt", kwargs.get("user"))
    assert isinstance(user, str)
    assert "[00:00:00.000] speaker: Fred owns the plan." in user

    # The "message" batch has one row with the expected id and start_seconds
    batches = field(build, "batches")
    message_batches = [b for b in batches if field(b, "entity") == "message"]
    assert len(message_batches) == 1
    batch = message_batches[0]
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"