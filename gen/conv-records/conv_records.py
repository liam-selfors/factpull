"""Conversation records: the shared shape for email chains, chat threads and
meeting transcripts, with JSON and JSON Lines round trips."""

import json
from dataclasses import dataclass, field

MEDIA = ("email", "chat", "meeting")


class ConversationFormatError(ValueError):
    pass


@dataclass
class Participant:
    participant_id: str
    display_name: str
    email: str | None = None
    handle: str | None = None


@dataclass
class Message:
    message_id: str
    conversation_id: str
    sender: str
    sent_at: str | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    reply_to: str | None = None
    text: str = None
    location: str | None = None


@dataclass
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


def _required_str(d, key):
    if key not in d:
        raise ConversationFormatError(f"missing required key: {key}")
    value = d[key]
    if not isinstance(value, str):
        raise ConversationFormatError(f"key {key} must be a string")
    return value


def _optional_number(d, key):
    value = d.get(key)
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, (int, float))
    ):
        raise ConversationFormatError(f"key {key} must be a number")
    return value


def _list(d, key):
    value = d.get(key, [])
    if not isinstance(value, list):
        raise ConversationFormatError(f"key {key} must be a list")
    return value


def _participant_from_dict(d):
    return Participant(
        participant_id=_required_str(d, "participant_id"),
        display_name=_required_str(d, "display_name"),
        email=d.get("email"),
        handle=d.get("handle"),
    )


def _message_from_dict(d):
    message_id = _required_str(d, "message_id")
    conversation_id = _required_str(d, "conversation_id")
    sender = _required_str(d, "sender")
    sent_at = d.get("sent_at")
    start_seconds = _optional_number(d, "start_seconds")
    end_seconds = _optional_number(d, "end_seconds")
    reply_to = d.get("reply_to")
    text = _required_str(d, "text")
    return Message(
        message_id=message_id,
        conversation_id=conversation_id,
        sender=sender,
        sent_at=sent_at,
        start_seconds=start_seconds,
        end_seconds=end_seconds,
        reply_to=reply_to,
        text=text,
        location=d.get("location"),
    )


def conversation_from_dict(d):
    conversation_id = _required_str(d, "conversation_id")
    source_id = _required_str(d, "source_id")
    if "medium" not in d:
        raise ConversationFormatError("missing required key: medium")
    medium = d["medium"]
    if medium not in MEDIA:
        raise ConversationFormatError(f"key medium must be one of {MEDIA}")
    title = d.get("title")
    started = d.get("started_at")
    participants = [_participant_from_dict(p) for p in _list(d, "participants")]
    messages = [_message_from_dict(m) for m in _list(d, "messages")]
    return Conversation(
        conversation_id=conversation_id,
        source_id=source_id,
        medium=medium,
        title=title,
        started_at=started,
        participants=participants,
        messages=messages,
    )


def write_conversations(conversations, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for c in conversations:
            f.write(json.dumps(to_dict(c), ensure_ascii=False))
            f.write("\n")


def read_conversations(path):
    result = []
    with open(path, "r", encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ConversationFormatError(
                    f"line {number}: invalid JSON: {exc}"
                ) from exc
            try:
                result.append(conversation_from_dict(data))
            except ConversationFormatError as exc:
                raise ConversationFormatError(f"line {number}: {exc}") from exc
    return result


def started_at(messages):
    return min((m.sent_at for m in messages if m.sent_at is not None), default=None)
