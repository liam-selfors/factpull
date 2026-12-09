"""Conversation records: one shape for email chains, chat threads and meeting transcripts."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields

MEDIA = ("email", "chat", "meeting")


class ConversationFormatError(ValueError):
    """Raised when a dict or file line is not a valid conversation."""


@dataclass(kw_only=True)
class Participant:
    participant_id: str
    display_name: str
    email: str | None = None
    handle: str | None = None


@dataclass(kw_only=True)
class Message:
    message_id: str
    conversation_id: str
    sender: str
    sent_at: str | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    reply_to: str | None = None
    text: str
    location: str | None = None


@dataclass(kw_only=True)
class Conversation:
    conversation_id: str
    source_id: str
    medium: str
    title: str | None = None
    started_at: str | None = None
    participants: list[Participant] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)


def to_dict(obj: Participant | Message | Conversation) -> dict:
    out = {}
    for f in fields(obj):
        value = getattr(obj, f.name)
        if isinstance(value, list):
            value = [to_dict(item) for item in value]
        out[f.name] = value
    return out


# Field kinds: "str" (required string), "optstr" (optional string),
# "optnum" (optional number, not boolean), "list" (optional list of objects).
_PARTICIPANT_FIELDS = (
    ("participant_id", "str"),
    ("display_name", "str"),
    ("email", "optstr"),
    ("handle", "optstr"),
)

_MESSAGE_FIELDS = (
    ("message_id", "str"),
    ("conversation_id", "str"),
    ("sender", "str"),
    ("sent_at", "optstr"),
    ("start_seconds", "optnum"),
    ("end_seconds", "optnum"),
    ("reply_to", "optstr"),
    ("text", "str"),
    ("location", "optstr"),
)


def _build(cls, d, spec, name):
    if not isinstance(d, dict):
        raise ConversationFormatError(f"{name}: expected a JSON object")
    kwargs = {}
    for key, kind in spec:
        if kind == "str":
            if key not in d:
                raise ConversationFormatError(f"missing required key {key!r}")
            value = d[key]
            if not isinstance(value, str):
                raise ConversationFormatError(f"key {key!r} must be a string")
        elif key not in d:
            continue
        else:
            value = d[key]
            if value is not None:
                if kind == "optstr" and not isinstance(value, str):
                    raise ConversationFormatError(f"key {key!r} must be a string or null")
                if kind == "optnum" and (
                    isinstance(value, bool) or not isinstance(value, (int, float))
                ):
                    raise ConversationFormatError(f"key {key!r} must be a number or null")
        kwargs[key] = value
    return cls(**kwargs)


def _build_list(d, key, cls, spec):
    if key not in d:
        return None
    value = d[key]
    if not isinstance(value, list):
        raise ConversationFormatError(f"key {key!r} must be a list")
    return [_build(cls, item, spec, key) for item in value]


def conversation_from_dict(d: dict) -> Conversation:
    conv = _build(
        Conversation,
        d,
        (
            ("conversation_id", "str"),
            ("source_id", "str"),
            ("medium", "str"),
        ),
        "conversation",
    )
    if conv.medium not in MEDIA:
        raise ConversationFormatError(
            f"key 'medium' must be one of {', '.join(MEDIA)}, got {conv.medium!r}"
        )
    for key in ("title", "started_at"):
        if key in d:
            value = d[key]
            if value is not None and not isinstance(value, str):
                raise ConversationFormatError(f"key {key!r} must be a string or null")
            setattr(conv, key, value)
    participants = _build_list(d, "participants", Participant, _PARTICIPANT_FIELDS)
    if participants is not None:
        conv.participants = participants
    messages = _build_list(d, "messages", Message, _MESSAGE_FIELDS)
    if messages is not None:
        conv.messages = messages
    return conv


def write_conversations(conversations: list[Conversation], path: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        for conv in conversations:
            fh.write(json.dumps(to_dict(conv), ensure_ascii=False))
            fh.write("\n")


def read_conversations(path: str) -> list[Conversation]:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    result = []
    for lineno, line in enumerate(content.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ConversationFormatError(f"line {lineno}: invalid JSON: {exc}") from exc
        try:
            result.append(conversation_from_dict(data))
        except ConversationFormatError as exc:
            raise ConversationFormatError(f"line {lineno}: {exc}") from exc
    return result


def started_at(messages: list[Message]) -> str | None:
    times = [m.sent_at for m in messages if m.sent_at is not None]
    return min(times) if times else None
