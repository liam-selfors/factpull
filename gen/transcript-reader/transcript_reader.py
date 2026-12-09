"""Read WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys


class TranscriptReadError(Exception):
    """Raised when a transcript file or timestamp cannot be read."""


_DEP_NAME = "conv_records"
_DEP_SLUG = "conv-records"

_TS_HOURS = re.compile(r"(\d{2,}):(\d{2}):(\d{2})[.,](\d{3})")
_TS_MINUTES = re.compile(r"(\d{2}):(\d{2})\.(\d{3})")
_VOICE = re.compile(r"<v(?:\.[^\s>]+)*\s+([^>]*)>")
_COLON = re.compile(r"([^:<>]{1,40}):\s+(.+)")
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_conv_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_file = os.path.realpath(os.path.join(dep_dir, _DEP_NAME + ".py"))
    existing = sys.modules.get(_DEP_NAME)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == dep_file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_NAME, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = module
    spec.loader.exec_module(module)
    return module


def parse_timestamp(text: str) -> float:
    m = _TS_HOURS.fullmatch(text)
    if m:
        h, mi, s, ms = (int(g) for g in m.groups())
    else:
        m = _TS_MINUTES.fullmatch(text)
        if not m:
            raise TranscriptReadError(f"invalid timestamp: {text!r}")
        h = 0
        mi, s, ms = (int(g) for g in m.groups())
    return (h * 3600000 + mi * 60000 + s * 1000 + ms) / 1000


def format_offset(seconds: float) -> str:
    total = int(round(seconds * 1000))
    h, rem = divmod(total, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _split_blocks(lines):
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


def _clean(text):
    speaker = None
    m = _VOICE.match(text)
    if m:
        speaker = m.group(1).strip()
    else:
        m = _COLON.match(text)
        if m and not m.group(1).strip().isdigit():
            speaker = m.group(1).strip()
            text = m.group(2)
    text = _TAG.sub("", text)
    text = (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", "\u00a0")
        .replace("&amp;", "&")
    )
    text = _SPACE.sub(" ", text).strip()
    return speaker, text


def read_transcript(path: str, source_id: str, *, repo_root: str = ".") -> "Conversation":
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError(f"unsupported transcript extension: {path}")
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if ext == ".vtt" and not lines[0].startswith("WEBVTT"):
        raise TranscriptReadError(f"missing WEBVTT header: {path}")

    blocks = _split_blocks(lines)
    if ext == ".vtt":
        blocks = blocks[1:]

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
        speaker, cue_text = _clean(" ".join(block[timing_index + 1:]))
        if not cue_text:
            continue
        cues.append((speaker, cue_text, start, end))

    if not cues:
        raise TranscriptReadError(f"no cues in transcript: {path}")

    groups = []
    for speaker, cue_text, start, end in cues:
        if groups and groups[-1][0] == speaker:
            groups[-1][1].append(cue_text)
            groups[-1][3] = end
        else:
            groups.append([speaker, [cue_text], start, end])

    cr = _load_conv_records(repo_root)
    messages = []
    participants = []
    seen = set()
    for n, (speaker, texts, start, end) in enumerate(groups, 1):
        sender = "speaker:unknown" if speaker is None else f"speaker:{speaker}"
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
                    display_name="Unknown speaker" if speaker is None else speaker,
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
