"""Transcript Reader: reads WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"

_SKIP_PREFIXES = ("NOTE", "STYLE", "REGION")

_TS_DOT = re.compile(r"(?:([0-9]{2,}):)?([0-9]{2}):([0-9]{2})\.([0-9]{3})")
_TS_COMMA = re.compile(r"([0-9]{2,}):([0-9]{2}):([0-9]{2}),([0-9]{3})")
_VOICE = re.compile(r"<v(?:\.[^\s>]+)?\s+([^>]*)>")
_COLON = re.compile(r"([^:<>]{1,40}):\s+(.+)")
_DIGITS = re.compile(r"[0-9]+")
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


class TranscriptReadError(Exception):
    """Raised when a transcript cannot be read."""


def _find_tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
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
        tool_root = _find_tool_root()
        if tool_root is not None:
            dep_dir = os.path.join(tool_root, "gen", _DEP_SLUG)
    dep_file = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == dep_file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def parse_timestamp(text: str) -> float:
    m = _TS_DOT.fullmatch(text)
    if m is None:
        m = _TS_COMMA.fullmatch(text)
    if m is None:
        raise TranscriptReadError(f"invalid timestamp: {text!r}")
    hours = int(m.group(1)) if m.group(1) is not None else 0
    return hours * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000.0


def format_offset(seconds: float) -> str:
    total_ms = round(seconds * 1000)
    hours, rem = divmod(total_ms, 3600000)
    minutes, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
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


def _clean(text):
    text = _TAG.sub("", text)
    text = (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
    )
    return _SPACE.sub(" ", text).strip()


def _speaker_and_text(text):
    m = _VOICE.match(text)
    if m is not None:
        return m.group(1).strip(), text
    m = _COLON.fullmatch(text)
    if m is not None and _DIGITS.fullmatch(m.group(1)) is None:
        return m.group(1).strip(), m.group(2)
    return None, text


def _parse_cues(text, is_vtt):
    cues = []
    blocks = _split_blocks(text)
    if is_vtt:
        blocks = blocks[1:]
    for block in blocks:
        if block[0].startswith(_SKIP_PREFIXES):
            continue
        timing_index = None
        for i, line in enumerate(block):
            if "-->" in line:
                timing_index = i
                break
        if timing_index is None:
            continue
        before, after = block[timing_index].split("-->", 1)
        start = parse_timestamp(before.strip().split(" ")[0])
        end = parse_timestamp(after.strip().split(" ")[0])
        raw = " ".join(block[timing_index + 1:])
        speaker, body = _speaker_and_text(raw)
        body = _clean(body)
        if not body:
            continue
        cues.append((speaker, body, start, end))
    return cues


def read_transcript(path: str, source_id: str, *, repo_root: str = ".") -> "Conversation":
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError(f"unsupported transcript extension: {path}")
    with open(path, "rb") as f:
        text = f.read().decode("utf-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    is_vtt = ext == ".vtt"
    if is_vtt and not text.split("\n", 1)[0].startswith("WEBVTT"):
        raise TranscriptReadError(f"missing WEBVTT header: {path}")
    cues = _parse_cues(text, is_vtt)
    if not cues:
        raise TranscriptReadError(f"no cues in transcript: {path}")

    groups = []
    for speaker, body, start, end in cues:
        if groups and groups[-1][0] == speaker:
            groups[-1][1].append(body)
            groups[-1][3] = end
        else:
            groups.append([speaker, [body], start, end])

    cr = _load_conv_records(repo_root)
    Conversation = getattr(cr, "Conversation")
    Message = getattr(cr, "Message")
    Participant = getattr(cr, "Participant")

    messages = []
    participants = []
    seen = set()
    for n, (speaker, texts, start, end) in enumerate(groups, start=1):
        sender = f"speaker:{speaker}" if speaker is not None else "speaker:unknown"
        messages.append(
            Message(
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
                Participant(
                    participant_id=sender,
                    display_name=speaker if speaker is not None else "Unknown speaker",
                    email=None,
                    handle=None,
                )
            )

    return Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="meeting",
        title=os.path.splitext(os.path.basename(path))[0],
        started_at=None,
        participants=participants,
        messages=messages,
    )
