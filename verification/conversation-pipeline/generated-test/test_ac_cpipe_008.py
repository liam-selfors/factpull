# hotdocs-criterion: sha256:48eef1fc5772c21fa478cf713edaea786c65febc8ec21eabe38d0ad4400443e8
import hashlib
import json
import os
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_008_audio_source_built_from_cached_transcript(tmp_path, monkeypatch):
    # Run from a directory without gen/ so dependencies come from the tool root.
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    c = tmp_path / "cache"
    c.mkdir()
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    audio_path = sources_dir / "m.ogg"
    audio_path.write_bytes(b"ogg")

    digest = hashlib.sha256(b"ogg").hexdigest()
    transcripts = c / "transcripts"
    transcripts.mkdir()
    (transcripts / (digest + "-small.json")).write_text(
        '[[0.0, 2.0, "Fred owns the plan."]]', encoding="utf-8"
    )

    source = types.SimpleNamespace(
        source_id="sources/m.ogg", path=str(audio_path), media_type="audio/ogg"
    )

    calls = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(c), call=stub
    )

    # is_conversation_source
    assert conversation_pipeline.is_conversation_source(source) is True
    for mt in ("audio/wav", "audio/mpeg", "audio/mp4", "audio/flac", "audio/webm"):
        other = types.SimpleNamespace(source_id="sources/x", path=str(audio_path), media_type=mt)
        assert conversation_pipeline.is_conversation_source(other) is True, mt

    # Counts
    assert list(field(result, "skipped")) == []
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    # Stub called once with the rendered line
    assert len(calls) == 1, calls
    assert "[00:00:00.000] speaker: Fred owns the plan." in calls[0]["user"]

    # Message batch
    batches = field(result, "batches")
    message_batches = [b for b in batches if field(b, "entity") == "message"]
    assert len(message_batches) == 1
    mb = message_batches[0]
    columns = list(field(mb, "columns"))
    rows = [list(r) for r in field(mb, "rows")]
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("message_id")] == "sources/m.ogg#1"
    assert row[columns.index("start_seconds")] == "0.0"