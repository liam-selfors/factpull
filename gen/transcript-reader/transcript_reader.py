"""Transcript Reader: reads WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"

_TS_HOURS = re.compile(r"([0-9]{2,}):([0-9]{2}):([0-9]{2})[.,]([0-9]{3})")
_TS_MINUTES = re.compile(r"([0-9]{2}):([0-9]{2})\.([0-9]{3})")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]*)>")
_COLON_SPEAKER = re.compile(r"^([^:<>]{1,40}):\s+(.+)$", re.DOTALL)
_TAG = re.compile(r"<[^>]*>")
_ENTITY = re.compile(r"&(amp|lt|gt|nbsp);")
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "nbsp": "\u00a0"}
_SPACES = re.compile(r"\s+")


class TranscriptReadError(Exception):
    pass


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    current = here
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load_conv_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        root = _tool_root()
        if root is not None:
            dep_dir = os.path.join(root, "gen", _DEP_SLUG)
    dep_file = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == dep_file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def parse_timestamp(text: str) -> float:
    m = _TS_HOURS.fullmatch(text)
    if m:
        h, mi, s, ms = m.groups()
        return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000.0
    m = _TS_MINUTES.fullmatch(text)
    if m:
        mi, s, ms = m.groups()
        return int(mi) * 60 + int(s) + int(ms) / 1000.0
    raise TranscriptReadError(f"invalid timestamp: {text!r}")


def format_offset(seconds: float) -> str:
    total_ms = int(round(seconds * 1000))
    hours, rest = divmod(total_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _read_text(path):
    with open(path, "rb") as f:
        text = f.read().decode("utf-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _blocks(lines):
    blocks = []
    current = []
    for line in lines:
        if line.strip() == "":
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _parse_cues(blocks, is_vtt):
    cues = []
    for index, block in enumerate(blocks):
        if is_vtt and index == 0:
            continue
        if block[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        timing_index = None
        for i, line in enumerate(block):
            if "-->" in line:
                timing_index = i
                break
        if timing_index is None:
            continue
        before, after = block[timing_index].split("-->", 1)
        start = parse_timestamp(before.strip().split(" ", 1)[0])
        end = parse_timestamp(after.strip().split(" ", 1)[0])
        text = " ".join(block[timing_index + 1:])
        cues.append((start, end, text))
    return cues


def _speaker_and_text(text):
    speaker = None
    m = _VOICE.match(text)
    if m:
        speaker = m.group(1).strip()
    else:
        m = _COLON_SPEAKER.match(text)
        if m and not m.group(1).strip().isdigit():
            speaker = m.group(1).strip()
            text = m.group(2)
    text = _TAG.sub("", text)
    text = _ENTITY.sub(lambda mm: _ENTITIES[mm.group(1)], text)
    text = _SPACES.sub(" ", text).strip()
    return speaker, text


def read_transcript(path: str, source_id: str, *, repo_root: str = ".") -> "Conversation":
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError(f"{path}: unsupported transcript extension")
    is_vtt = ext == ".vtt"
    text = _read_text(path)
    lines = text.split("\n")
    if is_vtt and not lines[0].startswith("WEBVTT"):
        raise TranscriptReadError(f"{path}: missing WEBVTT header")
    cues = _parse_cues(_blocks(lines), is_vtt)
    if not cues:
        raise TranscriptReadError(f"{path}: no cues found")

    cr = _load_conv_records(repo_root)

    groups = []
    for start, end, raw in cues:
        speaker, cleaned = _speaker_and_text(raw)
        if cleaned == "":
            continue
        if groups and groups[-1][0] == speaker:
            groups[-1][1].append(cleaned)
            groups[-1][3] = end
        else:
            groups.append([speaker, [cleaned], start, end])

    messages = []
    participants = []
    seen = set()
    for n, (speaker, texts, start, end) in enumerate(groups, 1):
        sender = f"speaker:{speaker}" if speaker is not None else "speaker:unknown"
        messages.append(cr.Message(
            message_id=f"{source_id}#{n}",
            conversation_id=source_id,
            sender=sender,
            sent_at=None,
            start_seconds=start,
            end_seconds=end,
            reply_to=None,
            text=" ".join(texts),
            location=format_offset(start),
        ))
        if sender not in seen:
            seen.add(sender)
            participants.append(cr.Participant(
                participant_id=sender,
                display_name=speaker if speaker is not None else "Unknown speaker",
                email=None,
                handle=None,
            ))

    return cr.Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="meeting",
        title=os.path.splitext(os.path.basename(path))[0],
        started_at=None,
        participants=participants,
        messages=messages,
    )
