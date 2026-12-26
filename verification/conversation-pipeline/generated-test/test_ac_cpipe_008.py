# hotdocs-criterion: sha256:10017bf16721c074e82a20f5207ca6cfeecbc4f6b23da76aa9fb4814b964c4d4
import hashlib
import json
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_is_read_from_transcript_cache(tmp_path):
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    audio_path = work / "sources" / "m.ogg"
    audio_bytes = b"ogg"
    audio_path.write_bytes(audio_bytes)

    c = tmp_path / "cache"
    digest = hashlib.sha256(audio_bytes).hexdigest()
    transcripts = c / "transcripts"
    transcripts.mkdir(parents=True)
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

    def stub(system, user, schema, **kwargs):
        calls.append((system, user, schema, kwargs))
        return json.loads(json.dumps(reply))

    assert conversation_pipeline.is_conversation_source(source) is True
    for media_type in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = types.SimpleNamespace(
            source_id="sources/x", path=str(audio_path), media_type=media_type
        )
        assert conversation_pipeline.is_conversation_source(other) is True, media_type

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(c), call=stub
    )

    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert len(calls) == 1
    user_prompt = calls[0][1]
    assert "[00:00:00.000] speaker: Fred owns the plan." in user_prompt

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