"""Audio Reader: transcribes meeting recordings into one meeting conversation."""

import hashlib
import importlib.util
import json
import os
import sys

AUDIO_MODEL = "small"
EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".webm")
PARTICIPANT_NAME = "speaker"


class AudioReadError(Exception):
    pass


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, module_name, repo_root):
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    file_path = os.path.realpath(os.path.join(directory, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def whisper_transcribe(path, model):
    try:
        import faster_whisper
    except ImportError as exc:
        raise AudioReadError(
            f"{path}: faster-whisper is not installed ({exc}); "
            "run pip install faster-whisper"
        )
    whisper = faster_whisper.WhisperModel(model, device="cpu", compute_type="int8")
    segments, _info = whisper.transcribe(path, vad_filter=True, beam_size=5)
    return [(float(s.start), float(s.end), s.text) for s in segments]


def read_audio(path, source_id, *, transcribe=None, model=AUDIO_MODEL,
               cache_dir=None, repo_root="."):
    if os.path.splitext(path)[1].lower() not in EXTENSIONS:
        raise AudioReadError(f"{path}: unsupported audio extension")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise AudioReadError(f"{path}: cannot read file: {exc}")

    cache_file = None
    if cache_dir is not None:
        digest = hashlib.sha256(data).hexdigest()
        cache_file = os.path.join(cache_dir, "transcripts", f"{digest}-{model}.json")

    if cache_file is not None and os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as fh:
            segments = json.load(fh)
    else:
        fn = transcribe if transcribe is not None else whisper_transcribe
        try:
            segments = fn(path, model)
        except AudioReadError:
            raise
        except Exception as exc:
            raise AudioReadError(f"{path}: transcription failed: {exc}")
        if cache_file is not None:
            os.makedirs(os.path.dirname(cache_file), exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as fh:
                fh.write(json.dumps([[s[0], s[1], s[2]] for s in segments],
                                    ensure_ascii=False))

    records = _load("conv-records", "conv_records", repo_root)
    transcript = _load("transcript-reader", "transcript_reader", repo_root)
    format_offset = transcript.format_offset

    participant_id = "audio:" + source_id
    messages = []
    for start, end, text in segments:
        collapsed = " ".join(text.split())
        if collapsed == "":
            continue
        k = len(messages) + 1
        start_seconds = round(float(start), 3)
        messages.append(records.Message(
            message_id=f"{source_id}#{k}",
            conversation_id=source_id,
            sender=participant_id,
            sent_at=None,
            start_seconds=start_seconds,
            end_seconds=round(float(end), 3),
            reply_to=None,
            text=collapsed,
            location=format_offset(start_seconds),
        ))
    if not messages:
        raise AudioReadError(f"{path}: no speech in transcript")

    participant = records.Participant(
        participant_id=participant_id,
        display_name=PARTICIPANT_NAME,
        email=None,
        handle=None,
    )
    return records.Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="meeting",
        title=os.path.splitext(os.path.basename(path))[0],
        started_at=None,
        participants=[participant],
        messages=messages,
    )
