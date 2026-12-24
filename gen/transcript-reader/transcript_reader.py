"""Transcript Reader: reads WebVTT and SubRip meeting transcripts into conversations."""

import importlib.util
import os
import re
import sys


class TranscriptReadError(Exception):
    pass


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    file = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == file:
        return existing
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_TS_HOURS = re.compile(r"([0-9]{2,}):([0-9]{2}):([0-9]{2})[.,]([0-9]{3})")
_TS_MINUTES = re.compile(r"([0-9]{2}):([0-9]{2})\.([0-9]{3})")


def parse_timestamp(text):
    m = _TS_HOURS.fullmatch(text)
    if m:
        h, mi, s, ms = (int(g) for g in m.groups())
        return h * 3600 + mi * 60 + s + ms / 1000.0
    m = _TS_MINUTES.fullmatch(text)
    if m:
        mi, s, ms = (int(g) for g in m.groups())
        return mi * 60 + s + ms / 1000.0
    raise TranscriptReadError(f"invalid timestamp: {text!r}")


def format_offset(seconds):
    total = int(round(seconds * 1000))
    h, rest = divmod(total, 3600000)
    m, rest = divmod(rest, 60000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


_VOICE = re.compile(r"<v(?:\.[^\s>]+)?[ \t]+([^>]*)>")
_LABEL = re.compile(r"^([^:<>]{1,40}):\s+(.+)$")
_TAG = re.compile(r"<[^>]*>")
_ENTITY = re.compile(r"&(amp|lt|gt|nbsp);")
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "nbsp": "\u00a0"}
_WS = re.compile(r"\s+")


def _speaker_and_text(cue_text):
    speaker = None
    text = cue_text
    m = _VOICE.match(cue_text)
    if m:
        speaker = m.group(1).strip()
    else:
        m = _LABEL.match(cue_text)
        if m and not re.fullmatch(r"[0-9]+", m.group(1)):
            speaker = m.group(1).strip()
            text = m.group(2)
    text = _TAG.sub("", text)
    text = _ENTITY.sub(lambda e: _ENTITIES[e.group(1)], text)
    text = _WS.sub(" ", text).strip()
    return speaker, text


def _blocks(text):
    blocks = []
    cur = []
    for line in text.split("\n"):
        if line.strip():
            cur.append(line)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def read_transcript(path, source_id, *, repo_root="."):
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".vtt", ".srt"):
        raise TranscriptReadError(f"{path}: unsupported transcript extension")
    conv_records = _load("conv-records", repo_root)
    text_decoder = _load("text-decoder", repo_root)
    text = text_decoder.read_text(path)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    blocks = _blocks(text)
    if ext == ".vtt":
        if not text.split("\n")[0].startswith("WEBVTT"):
            raise TranscriptReadError(f"{path}: missing WEBVTT header")
        blocks = blocks[1:]

    cues = []
    for block in blocks:
        if block[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        for i, line in enumerate(block):
            if "-->" in line:
                before, after = line.split("-->", 1)
                start = parse_timestamp(before.strip().split(" ", 1)[0])
                end = parse_timestamp(after.strip().split(" ", 1)[0])
                cues.append((start, end, " ".join(block[i + 1:])))
                break
    if not cues:
        raise TranscriptReadError(f"{path}: no cues")

    groups = []
    for start, end, cue_text in cues:
        speaker, clean = _speaker_and_text(cue_text)
        if not clean:
            continue
        if groups and groups[-1][0] == speaker:
            groups[-1][1].append(clean)
            groups[-1][3] = end
        else:
            groups.append([speaker, [clean], start, end])

    Message = conv_records.Message
    Participant = conv_records.Participant
    Conversation = conv_records.Conversation

    messages = []
    participants = []
    seen = set()
    for n, (speaker, texts, start, end) in enumerate(groups, 1):
        sender = "speaker:unknown" if speaker is None else f"speaker:{speaker}"
        messages.append(Message(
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
            participants.append(Participant(
                participant_id=sender,
                display_name="Unknown speaker" if speaker is None else speaker,
                email=None,
                handle=None,
            ))

    return Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="meeting",
        title=os.path.splitext(os.path.basename(path))[0],
        started_at=None,
        participants=participants,
        messages=messages,
    )
