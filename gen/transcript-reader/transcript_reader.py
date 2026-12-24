"""Transcript Reader: reads WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"

_TS_DOT = re.compile(r"(?:([0-9]{2,}):)?([0-9]{2}):([0-9]{2})\.([0-9]{3})")
_TS_COMMA = re.compile(r"([0-9]{2,}):([0-9]{2}):([0-9]{2}),([0-9]{3})")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]*)>")
_COLON_SPEAKER = re.compile(r"^([^:<>]{1,40}):\s+(.+)$", re.DOTALL)
_TAG = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")


class TranscriptReadError(Exception):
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


def _load_conv_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        root = _tool_root()
        if root is not None:
            dep_dir = os.path.join(root, "gen", _DEP_SLUG)
    dep_file = os.path.join(dep_dir, _DEP_MODULE + ".py")
    real = os.path.realpath(dep_file)
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def parse_timestamp(text):
    m = _TS_DOT.fullmatch(text)
    if m:
        hours = int(m.group(1)) if m.group(1) is not None else 0
    else:
        m = _TS_COMMA.fullmatch(text)
        if not m:
            raise TranscriptReadError(f"invalid timestamp: {text!r}")
        hours = int(m.group(1))
    return hours * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000


def format_offset(seconds):
    total_ms = int(round(seconds * 1000))
    hours, rest = divmod(total_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def _split_blocks(text):
    blocks = []
    current = []
    for line in text.split("\n"):
        if line.strip() == "":
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _speaker_and_text(cue_text):
    speaker = None
    text = cue_text
    m = _VOICE.match(cue_text)
    if m:
        speaker = m.group(1).strip()
    else:
        m = _COLON_SPEAKER.match(cue_text)
        if m and not m.group(1).isdigit():
            speaker = m.group(1).strip()
            text = m.group(2)
    text = _TAG.sub("", text)
    text = (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", "\u00a0")
        .replace("&amp;", "&")
    )
    text = _SPACES.sub(" ", text).strip()
    return speaker, text


def read_transcript(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError(f"unsupported transcript extension: {path}")
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        content = f.read()
    if content.startswith("\ufeff"):
        content = content[1:]
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    if ext == ".vtt" and not content.split("\n", 1)[0].startswith("WEBVTT"):
        raise TranscriptReadError(f"missing WEBVTT header: {path}")

    blocks = _split_blocks(content)
    if ext == ".vtt":
        blocks = blocks[1:]

    cue_count = 0
    cues = []
    for block in blocks:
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
        cue_count += 1
        speaker, text = _speaker_and_text(" ".join(block[timing_index + 1:]))
        if text == "":
            continue
        cues.append((speaker, text, start, end))

    if cue_count == 0:
        raise TranscriptReadError(f"no cues in transcript: {path}")

    groups = []
    for speaker, text, start, end in cues:
        if groups and groups[-1][0] == speaker:
            groups[-1][1].append(text)
            groups[-1][3] = end
        else:
            groups.append([speaker, [text], start, end])

    messages = []
    participants = []
    seen = set()
    for n, (speaker, texts, start, end) in enumerate(groups, 1):
        sender = f"speaker:{speaker}" if speaker is not None else "speaker:unknown"
        messages.append(
            cr.Message(
                message_id=f"{source_id}#{n}",
                conversation_id=source_id,
                sender=sender,
                sent_at=None,
                start_seconds=start,
                end_seconds=end,
                reply_to=None,
                text=" ".join(texts),
                location=format_offset(start),
            )
        )
        if sender not in seen:
            seen.add(sender)
            participants.append(
                cr.Participant(
                    participant_id=sender,
                    display_name=speaker if speaker is not None else "Unknown speaker",
                    email=None,
                    handle=None,
                )
            )

    return cr.Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="meeting",
        title=os.path.splitext(os.path.basename(path))[0],
        started_at=None,
        participants=participants,
        messages=messages,
    )
