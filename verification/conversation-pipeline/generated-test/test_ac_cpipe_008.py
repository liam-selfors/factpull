# hotdocs-criterion: sha256:1118814c5682e26f232291d8ad34830620e3b09946eae07623f26cbac005af73
import hashlib
import json
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_from_transcript_cache(tmp_path):
    c = tmp_path / "cache"
    c.mkdir()
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    audio_path = src_dir / "m.ogg"
    audio_path.write_bytes(b"ogg")

    digest = hashlib.sha256(b"ogg").hexdigest()
    transcripts = c / "transcripts"
    transcripts.mkdir()
    (transcripts / (digest + "-small.json")).write_text(
        '[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8"
    )

    log_path = tmp_path / "stub_calls.jsonl"

    def stub(system, user, schema, *args, **kwargs):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"system": system, "user": user}) + "\n")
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

    source = types.SimpleNamespace(
        source_id="sources/m.ogg", path=str(audio_path), media_type="audio/ogg"
    )

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(c), call=stub
    )

    # is_conversation_source
    assert conversation_pipeline.is_conversation_source(source) is True
    for mt in ["audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"]:
        other = types.SimpleNamespace(
            source_id="sources/x", path=str(audio_path), media_type=mt
        )
        assert conversation_pipeline.is_conversation_source(other) is True, mt

    # counts
    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    # stub called once with the rendered line
    assert log_path.exists()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    call = json.loads(lines[0])
    assert "[00:00:00.000] speaker: Fred owns the plan." in call["user"]

    # message batch
    batches = list(field(result, "batches"))
    message_batches = [b for b in batches if field(b, "entity") == "message"]
    assert len(message_batches) == 1
    mb = message_batches[0]
    columns = list(field(mb, "columns"))
    rows = [list(r) for r in field(mb, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"