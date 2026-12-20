# hotdocs-criterion: sha256:349b6eae47596e2082421ee7ecc1c618a1f4767c1e7a89721e3e25b06c6f0c57
import sys
import types

import pytest

import audio_reader


def _install_fake_faster_whisper(monkeypatch, calls):
    fake = types.ModuleType("faster_whisper")

    class WhisperModel:
        def __init__(self, model, device=None, compute_type=None):
            calls.append(
                ("WhisperModel", {"model": model, "device": device, "compute_type": compute_type})
            )

        def transcribe(self, path, vad_filter=None, beam_size=None):
            calls.append(
                ("transcribe", {"path": path, "vad_filter": vad_filter, "beam_size": beam_size})
            )
            segments = iter([types.SimpleNamespace(start=0, end=1.5, text=" Hi")])
            info = types.SimpleNamespace(language="en")
            return segments, info

    fake.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    return fake


def test_whisper_transcribe_calls_faster_whisper_and_returns_float_tuples(monkeypatch):
    calls = []
    _install_fake_faster_whisper(monkeypatch, calls)

    result = audio_reader.whisper_transcribe("a.wav", "small")

    result = list(result)
    assert len(result) == 1
    seg = tuple(result[0])
    assert seg == (0.0, 1.5, " Hi")
    assert isinstance(seg[0], float)
    assert isinstance(seg[1], float)
    assert seg[2] == " Hi"

    model_calls = [c for c in calls if c[0] == "WhisperModel"]
    transcribe_calls = [c for c in calls if c[0] == "transcribe"]

    assert model_calls == [
        ("WhisperModel", {"model": "small", "device": "cpu", "compute_type": "int8"})
    ]
    assert transcribe_calls == [
        ("transcribe", {"path": "a.wav", "vad_filter": True, "beam_size": 5})
    ]


def test_whisper_transcribe_missing_faster_whisper_raises_audio_read_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    with pytest.raises(audio_reader.AudioReadError) as excinfo:
        audio_reader.whisper_transcribe("a.wav", "small")

    assert "pip install faster-whisper" in str(excinfo.value)


def test_constants():
    assert audio_reader.AUDIO_MODEL == "small"
    assert audio_reader.PARTICIPANT_NAME == "speaker"
    assert audio_reader.EXTENSIONS == (
        ".wav",
        ".mp3",
        ".m4a",
        ".flac",
        ".ogg",
        ".opus",
        ".webm",
    )