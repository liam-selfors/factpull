# hotdocs-criterion: sha256:faddcf1fee08c7792f89707f67d9cf945239ba86c221a792d7ec10875bdf24b8
from pathlib import Path

import pytest

import audio_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(audio_reader.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _recording_stub(segments):
    calls = []

    def stub(path, model):
        calls.append((path, model))
        return list(segments)

    return stub, calls


SEGMENTS = [
    (0.5, 2.25, " We ship  Friday. "),
    (2.5, 3.0, "   "),
    (61.0004, 63.5, "Bo owns\nthe notes."),
]


def test_read_audio_builds_conversation(tmp_path):
    audio = tmp_path / "standup.WAV"
    audio.write_bytes(b"RIFF-fake-audio")
    path = str(audio)
    stub, calls = _recording_stub(SEGMENTS)

    conv = audio_reader.read_audio(path, "sources/standup.WAV", transcribe=stub, repo_root=_tool_root())

    assert calls == [(path, "small")]

    sid = "sources/standup.WAV"
    pid = "audio:sources/standup.WAV"
    assert field(conv, "conversation_id") == sid
    assert field(conv, "source_id") == sid
    assert field(conv, "medium") == "meeting"
    assert field(conv, "title") == "standup"
    assert field(conv, "started_at") is None

    participants = list(field(conv, "participants"))
    assert len(participants) == 1
    p = participants[0]
    assert field(p, "participant_id") == pid
    assert field(p, "display_name") == "speaker"
    assert field(p, "email") is None
    assert field(p, "handle") is None

    expected = [
        {
            "message_id": "sources/standup.WAV#1",
            "conversation_id": sid,
            "sender": pid,
            "sent_at": None,
            "start_seconds": 0.5,
            "end_seconds": 2.25,
            "reply_to": None,
            "text": "We ship Friday.",
            "location": "00:00:00.500",
        },
        {
            "message_id": "sources/standup.WAV#2",
            "conversation_id": sid,
            "sender": pid,
            "sent_at": None,
            "start_seconds": 61.0,
            "end_seconds": 63.5,
            "reply_to": None,
            "text": "Bo owns the notes.",
            "location": "00:01:01.000",
        },
    ]
    messages = list(field(conv, "messages"))
    assert len(messages) == len(expected)
    for msg, exp in zip(messages, expected):
        for name, value in exp.items():
            actual = field(msg, name)
            if name in ("start_seconds", "end_seconds"):
                assert isinstance(actual, float), name
            assert actual == value, (name, actual, value)


def test_unsupported_extension_raises_without_transcribing(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    stub, calls = _recording_stub(SEGMENTS)

    with pytest.raises(audio_reader.AudioReadError) as excinfo:
        audio_reader.read_audio(str(notes), "sources/notes.txt", transcribe=stub, repo_root=_tool_root())

    assert "notes.txt" in str(excinfo.value)
    assert calls == []


def test_missing_file_raises(tmp_path):
    missing = tmp_path / "missing.mp3"
    assert not missing.exists()
    stub, _calls = _recording_stub(SEGMENTS)

    with pytest.raises(audio_reader.AudioReadError) as excinfo:
        audio_reader.read_audio(str(missing), "sources/missing.mp3", transcribe=stub, repo_root=_tool_root())

    assert "missing.mp3" in str(excinfo.value)


def test_transcriber_exception_becomes_audio_read_error(tmp_path):
    audio = tmp_path / "standup.WAV"
    audio.write_bytes(b"RIFF-fake-audio")

    def failing(path, model):
        raise RuntimeError("decoder failed")

    with pytest.raises(audio_reader.AudioReadError) as excinfo:
        audio_reader.read_audio(str(audio), "sources/standup.WAV", transcribe=failing, repo_root=_tool_root())

    message = str(excinfo.value)
    assert "standup.WAV" in message
    assert "decoder failed" in message


def test_no_speech_raises(tmp_path):
    audio = tmp_path / "standup.WAV"
    audio.write_bytes(b"RIFF-fake-audio")
    stub, _calls = _recording_stub([(0.0, 1.0, "  ")])

    with pytest.raises(audio_reader.AudioReadError) as excinfo:
        audio_reader.read_audio(str(audio), "sources/standup.WAV", transcribe=stub, repo_root=_tool_root())

    message = str(excinfo.value)
    assert "standup.WAV" in message
    assert "no speech" in message