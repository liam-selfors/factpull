"""Conversation records: one shape for email chains, chat threads and meeting transcripts."""

import json
from dataclasses import dataclass, field, fields

MEDIA = ("email", "chat", "meeting")


class ConversationFormatError(ValueError):
    pass


@dataclass(eq=True, kw_only=True)
class Participant:
    participant_id: str
    display_name: str
    email: str | None = None
    handle: str | None = None


@dataclass(eq=True, kw_only=True)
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


@dataclass(eq=True, kw_only=True)
class Conversation:
    conversation_id: str
    source_id: str
    medium: str
    title: str | None = None
    started_at: str | None = None
    participants: list = field(default_factory=list)
    messages: list = field(default_factory=list)


def _value_to_json(v):
    if isinstance(v, list):
        return [_value_to_json(x) for x in v]
    if isinstance(v, (Participant, Message, Conversation)):
        return to_dict(v)
    return v


def to_dict(obj):
    return {f.name: _value_to_json(getattr(obj, f.name)) for f in fields(obj)}


# Field kinds: "str" (required string), "ostr" (optional string),
# "onum" (optional number), "medium", or ("list", builder).
_PARTICIPANT_SPEC = (
    ("participant_id", "str"),
    ("display_name", "str"),
    ("email", "ostr"),
    ("handle", "ostr"),
)

_MESSAGE_SPEC = (
    ("message_id", "str"),
    ("conversation_id", "str"),
    ("sender", "str"),
    ("sent_at", "ostr"),
    ("start_seconds", "onum"),
    ("end_seconds", "onum"),
    ("reply_to", "ostr"),
    ("text", "str"),
    ("location", "ostr"),
)


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _build(d, spec, cls, path):
    if not isinstance(d, dict):
        raise ConversationFormatError(f"{path or 'conversation'}: expected an object")
    kwargs = {}
    for key, kind in spec:
        name = f"{path}.{key}" if path else key
        if key not in d:
            if kind in ("str", "medium"):
                raise ConversationFormatError(f"missing required key {name!r}")
            continue
        v = d[key]
        if kind == "str":
            if not isinstance(v, str):
                raise ConversationFormatError(f"key {name!r} must be a string")
        elif kind == "medium":
            if not isinstance(v, str) or v not in MEDIA:
                raise ConversationFormatError(f"key {name!r} must be one of {', '.join(MEDIA)}")
        elif kind == "ostr":
            if v is not None and not isinstance(v, str):
                raise ConversationFormatError(f"key {name!r} must be a string or null")
        elif kind == "onum":
            if v is not None and not _is_number(v):
                raise ConversationFormatError(f"key {name!r} must be a number or null")
        else:
            _, item_spec, item_cls = kind
            if not isinstance(v, list):
                raise ConversationFormatError(f"key {name!r} must be a list")
            v = [_build(item, item_spec, item_cls, f"{name}[{i}]") for i, item in enumerate(v)]
        kwargs[key] = v
    return cls(**kwargs)


_CONVERSATION_SPEC = (
    ("conversation_id", "str"),
    ("source_id", "str"),
    ("medium", "medium"),
    ("title", "ostr"),
    ("started_at", "ostr"),
    ("participants", ("list", _PARTICIPANT_SPEC, Participant)),
    ("messages", ("list", _MESSAGE_SPEC, Message)),
)


def conversation_from_dict(d):
    return _build(d, _CONVERSATION_SPEC, Conversation, "")


def write_conversations(conversations, path):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("".join(json.dumps(to_dict(c), ensure_ascii=False) + "\n" for c in conversations))


def read_conversations(path):
    with open(path, "r", encoding="utf-8", newline="") as fh:
        content = fh.read()
    result = []
    for lineno, line in enumerate(content.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ConversationFormatError(f"line {lineno}: invalid JSON: {exc.msg}") from None
        try:
            result.append(conversation_from_dict(d))
        except ConversationFormatError as exc:
            raise ConversationFormatError(f"line {lineno}: {exc}") from None
    return result


def started_at(messages):
    times = [m.sent_at for m in messages if m.sent_at is not None]
    return min(times) if times else None
