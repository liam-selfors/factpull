# hotdocs-criterion: sha256:10d9702aa67a5548047d76828cf0e8266faaf17e6473af525e73f129d5d92b4d
import hashlib
import os

import audio_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _all_files(root):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            found.add(os.path.join(dirpath, name))
    return found


def test_ac_audio_002_cache_by_digest_and_model(tmp_path):
    content = b"ogg-bytes"
    audio = tmp_path / "m.ogg"
    audio.write_bytes(content)
    path = str(audio)
    c = tmp_path / "cache"
    c.mkdir()
    cache_dir = str(c)

    calls = []

    def stub(p, model):
        calls.append((p, model))
        return [(1.0, 2.0, "Plastic case, élan.")]

    first = audio_reader.read_audio(path, "m.ogg", transcribe=stub, model="tiny", cache_dir=cache_dir)
    second = audio_reader.read_audio(path, "m.ogg", transcribe=stub, model="tiny", cache_dir=cache_dir)

    # Stub called once, with (path, "tiny")
    assert calls == [(path, "tiny")]

    # Cache file exists with exact UTF-8 text
    digest = hashlib.sha256(content).hexdigest()
    cache_file = c / "transcripts" / (digest + "-tiny.json")
    assert cache_file.is_file()
    assert cache_file.read_bytes().decode("utf-8") == '[[1.0, 2.0, "Plastic case, élan."]]'

    # Both calls return equal Conversations with one message of the given text
    assert first == second
    for conv in (first, second):
        messages = field(conv, "messages")
        assert len(messages) == 1
        assert field(messages[0], "text") == "Plastic case, élan."

    # A different model misses the cache
    audio_reader.read_audio(path, "m.ogg", transcribe=stub, model="base", cache_dir=cache_dir)
    assert len(calls) == 2
    assert calls[1] == (path, "base")

    # No cache_dir: transcribe is called and nothing new is written under c
    before = _all_files(cache_dir)
    audio_reader.read_audio(path, "m.ogg", transcribe=stub)
    assert len(calls) == 3
    after = _all_files(cache_dir)
    assert after == before