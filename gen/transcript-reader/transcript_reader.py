"""Transcript Reader: reads WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys

__all__ = ["read_transcript", "parse_timestamp", "format_offset", "TranscriptReadError"]


class TranscriptReadError(Exception):
    """Raised when a transcript file cannot be read."""


_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"

_TS_LONG = re.compile(r"([0-9]{2,}):([0-9]{2}):([0-9]{2})[.,]([0-9]{3})")
_TS_SHORT = re.compile(r"([0-9]{2}):([0-9]{2})\.([0-9]{3})")
_VOICE = re.compile(r"^<v(?:\.[^ \t>]+)?[ \t]+([^>]*)>")
_COLON = re.compile(r"^([^:<>]{1,40}):\s+(.+)$")
_TAG = re.compile(r"<[^>]*>")
_WS = re.compile(r"\s+")
_SKIP_PREFIXES = ("NOTE", "STYLE", "REGION", "WEBVTT")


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


def _load_dependency(repo_root):
    rel = os.path.join("gen", _DEP_SLUG)
    base = os.path.join(repo_root, rel)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    file_path = os.path.realpath(os.path.join(base, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def parse_timestamp(text):
    m = _TS_LONG.fullmatch(text)
    if m:
        h, mi, s, ms = m.groups()
        return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000.0
    m = _TS_SHORT.fullmatch(text)
    if m:
        mi, s, ms = m.groups()
        return int(mi) * 60 + int(s) + int(ms) / 1000.0
    raise TranscriptReadError("invalid timestamp: %r" % (text,))


def format_offset(seconds):
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return "%02d:%02d:%02d.%03d" % (h, m, s, ms)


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


def _cut(part):
    return part.strip().split(" ", 1)[0]


def _parse_cues(text):
    cues = []
    for block in _split_blocks(text):
        if block[0].startswith(_SKIP_PREFIXES):
            continue
        for i, line in enumerate(block):
            if "-->" in line:
                before, after = line.split("-->", 1)
                start = parse_timestamp(_cut(before))
                end = parse_timestamp(_cut(after))
                cues.append((start, end, " ".join(block[i + 1:])))
                break
    return cues


def _clean(text):
    text = _TAG.sub("", text)
    text = (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
    )
    return _WS.sub(" ", text).strip()


def _speaker(text):
    m = _VOICE.match(text)
    if m:
        return m.group(1).strip(), text
    m = _COLON.match(text)
    if m and not m.group(1).isdigit():
        return m.group(1).strip(), m.group(2)
    return None, text


def read_transcript(path, source_id, *, repo_root="."):
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError("unsupported transcript extension: %s" % path)
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if ext == ".vtt" and not text.split("\n", 1)[0].startswith("WEBVTT"):
        raise TranscriptReadError("missing WEBVTT header: %s" % path)
    cues = _parse_cues(text)
    if not cues:
        raise TranscriptReadError("no cues in transcript: %s" % path)

    groups = []
    for start, end, raw in cues:
        name, rest = _speaker(raw)
        cleaned = _clean(rest)
        if not cleaned:
            continue
        if groups and groups[-1]["name"] == name:
            groups[-1]["texts"].append(cleaned)
            groups[-1]["end"] = end
        else:
            groups.append({"name": name, "texts": [cleaned], "start": start, "end": end})

    mod = _load_dependency(repo_root)
    Conversation = getattr(mod, "Conversation")
    Message = getattr(mod, "Message")
    Participant = getattr(mod, "Participant")

    messages = []
    participants = []
    seen = set()
    for n, g in enumerate(groups, 1):
        name = g["name"]
        sender = "speaker:%s" % (name if name is not None else "unknown")
        messages.append(
            Message(
                message_id="%s#%d" % (source_id, n),
                conversation_id=source_id,
                sender=sender,
                sent_at=None,
                start_seconds=g["start"],
                end_seconds=g["end"],
                reply_to=None,
                text=" ".join(g["texts"]),
                location=format_offset(g["start"]),
            )
        )
        if sender not in seen:
            seen.add(sender)
            participants.append(
                Participant(
                    participant_id=sender,
                    display_name=name if name is not None else "Unknown speaker",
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
