"""Conversation records: the shared shape of email chains, chat threads,
meeting transcripts and documents, with JSON and JSON Lines round trips."""

import json
from dataclasses import dataclass, field

MEDIA = ("email", "chat", "meeting", "document")


class ConversationFormatError(ValueError):
    """Raised when a dict or a conversations file line is not a valid conversation."""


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
    participants: list = field(default_factory=list)
    messages: list = field(default_factory=list)


def _participant_dict(p):
    return {
        "participant_id": p.participant_id,
        "display_name": p.display_name,
        "email": p.email,
        "handle": p.handle,
    }


def _message_dict(m):
    return {
        "message_id": m.message_id,
        "conversation_id": m.conversation_id,
        "sender": m.sender,
        "sent_at": m.sent_at,
        "start_seconds": m.start_seconds,
        "end_seconds": m.end_seconds,
        "reply_to": m.reply_to,
        "text": m.text,
        "location": m.location,
    }


def _conversation_dict(c):
    return {
        "conversation_id": c.conversation_id,
        "source_id": c.source_id,
        "medium": c.medium,
        "title": c.title,
        "started_at": c.started_at,
        "participants": [_participant_dict(p) for p in c.participants],
        "messages": [_message_dict(m) for m in c.messages],
    }


def to_dict(obj):
    if isinstance(obj, Conversation):
        return _conversation_dict(obj)
    if isinstance(obj, Message):
        return _message_dict(obj)
    return _participant_dict(obj)


# Field kinds: "str", "num", or a callable for nested lists.
_PARTICIPANT_FIELDS = (
    ("participant_id", True, "str"),
    ("display_name", True, "str"),
    ("email", False, "str"),
    ("handle", False, "str"),
)

_MESSAGE_FIELDS = (
    ("message_id", True, "str"),
    ("conversation_id", True, "str"),
    ("sender", True, "str"),
    ("sent_at", False, "str"),
    ("start_seconds", False, "num"),
    ("end_seconds", False, "num"),
    ("reply_to", False, "str"),
    ("text", True, "str"),
    ("location", False, "str"),
)


def _check_object(value, name):
    if not isinstance(value, dict):
        raise ConversationFormatError(f"{name} must be a JSON object")


def _read_fields(d, fields):
    kwargs = {}
    for key, required, kind in fields:
        value = d.get(key)
        if value is None:
            if required:
                raise ConversationFormatError(f"missing required key {key!r}")
            continue
        if kind == "str":
            if not isinstance(value, str):
                raise ConversationFormatError(f"key {key!r} must be a string")
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConversationFormatError(f"key {key!r} must be a number")
        kwargs[key] = value
    return kwargs


def _read_list(d, key, fields, cls):
    value = d.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConversationFormatError(f"key {key!r} must be a list")
    items = []
    for item in value:
        _check_object(item, f"each item of {key!r}")
        items.append(cls(**_read_fields(item, fields)))
    return items


def conversation_from_dict(d):
    _check_object(d, "conversation")
    kwargs = _read_fields(
        d,
        (
            ("conversation_id", True, "str"),
            ("source_id", True, "str"),
            ("medium", True, "str"),
        ),
    )
    if kwargs["medium"] not in MEDIA:
        raise ConversationFormatError(
            f"key 'medium' must be one of {', '.join(MEDIA)}"
        )
    kwargs.update(
        _read_fields(d, (("title", False, "str"), ("started_at", False, "str")))
    )
    kwargs["participants"] = _read_list(
        d, "participants", _PARTICIPANT_FIELDS, Participant
    )
    kwargs["messages"] = _read_list(d, "messages", _MESSAGE_FIELDS, Message)
    return Conversation(**kwargs)


def write_conversations(conversations, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "".join(
                json.dumps(_conversation_dict(c), ensure_ascii=False) + "\n"
                for c in conversations
            )
        )


def read_conversations(path):
    conversations = []
    with open(path, "r", encoding="utf-8", newline="") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError as e:
                raise ConversationFormatError(
                    f"line {number}: invalid JSON: {e}"
                ) from e
            try:
                conversations.append(conversation_from_dict(d))
            except ConversationFormatError as e:
                raise ConversationFormatError(f"line {number}: {e}") from e
    return conversations


def started_at(messages):
    times = [m.sent_at for m in messages if m.sent_at is not None]
    return min(times) if times else None
