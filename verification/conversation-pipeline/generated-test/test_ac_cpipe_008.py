# hotdocs-criterion: sha256:12626c9f9595bf7a3612d023343f6316104038caf72e4c8ed10d25ba610345ba
import hashlib
import json
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_read_from_transcript_cache(tmp_path):
    data = b"ogg"
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    audio_path = sources_dir / "m.ogg"
    audio_path.write_bytes(data)

    cache_dir = tmp_path / "cache"
    transcripts = cache_dir / "transcripts"
    transcripts.mkdir(parents=True)
    digest = hashlib.sha256(data).hexdigest()
    (transcripts / (digest + "-small.json")).write_text(
        '[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8"
    )

    source = types.SimpleNamespace(
        source_id="sources/m.ogg", path=str(audio_path), media_type="audio/ogg"
    )

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"user": user}) + "\n")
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

    assert conversation_pipeline.is_conversation_source(source) is True
    for media_type in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = types.SimpleNamespace(
            source_id="sources/x", path=str(audio_path), media_type=media_type
        )
        assert conversation_pipeline.is_conversation_source(other) is True

    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert log_path.exists()
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    user_prompt = json.loads(lines[0])["user"]
    assert "[00:00:00.000] speaker: Fred owns the plan." in user_prompt

    message_batches = [
        b for b in field(result, "batches") if field(b, "entity") == "message"
    ]
    assert len(message_batches) == 1
    batch = message_batches[0]
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"