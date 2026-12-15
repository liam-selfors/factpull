# hotdocs-criterion: sha256:aadcc735f182661760bb3ea67f10afee18d551683eae7a8a62428b48aa6d005b
import copy

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_conversation():
    participant = conv_records.Participant(
        participant_id="ada@example.com",
        display_name="Ada Lovelace",
        email="ada@example.com",
        handle="ada",
    )
    message = conv_records.Message(
        message_id="<m2@example.com>",
        conversation_id="<m1@example.com>",
        sender="ada@example.com",
        sent_at="2025-03-01T09:30:00Z",
        start_seconds=12.5,
        end_seconds=20.0,
        reply_to="<m1@example.com>",
        text="Agreed, ship on Friday.",
        location="message 2",
    )
    return conv_records.Conversation(
        conversation_id="<m1@example.com>",
        source_id="sources/q1.mbox",
        medium="email",
        title="Launch date",
        started_at="2025-03-01T09:30:00Z",
        participants=[participant],
        messages=[message],
    )


def target_dict(d, level):
    if level == "conversation":
        return d
    if level == "participant":
        return d["participants"][0]
    if level == "message":
        return d["messages"][0]
    raise AssertionError(level)


def target_obj(obj, level):
    if level == "conversation":
        return obj
    if level == "participant":
        return field(obj, "participants")[0]
    if level == "message":
        return field(obj, "messages")[0]
    raise AssertionError(level)


REQUIRED = [
    ("conversation", "conversation_id"),
    ("conversation", "source_id"),
    ("conversation", "medium"),
    ("participant", "participant_id"),
    ("participant", "display_name"),
    ("message", "message_id"),
    ("message", "conversation_id"),
    ("message", "sender"),
    ("message", "text"),
]

OPTIONAL = [
    ("conversation", "title"),
    ("conversation", "started_at"),
    ("conversation", "participants"),
    ("conversation", "messages"),
    ("participant", "email"),
    ("participant", "handle"),
    ("message", "sent_at"),
    ("message", "start_seconds"),
    ("message", "end_seconds"),
    ("message", "reply_to"),
    ("message", "location"),
]

OPTIONAL_NULLABLE = [
    (level, key) for (level, key) in OPTIONAL
    if not (level == "conversation" and key in ("participants", "messages"))
]

WRONG_TYPE = [
    ("conversation", "title"),
    ("conversation", "started_at"),
    ("participant", "email"),
    ("participant", "handle"),
    ("message", "sent_at"),
    ("message", "reply_to"),
    ("message", "location"),
]


def test_to_dict_round_trips_full_conversation():
    original = make_conversation()
    d = conv_records.to_dict(original)
    assert conv_records.conversation_from_dict(d) == original


@pytest.mark.parametrize("level,key", REQUIRED)
def test_required_key_removed_raises(level, key):
    d = conv_records.to_dict(make_conversation())
    del target_dict(d, level)[key]
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert key in str(excinfo.value)


@pytest.mark.parametrize("level,key", REQUIRED)
def test_required_key_none_raises(level, key):
    d = conv_records.to_dict(make_conversation())
    target_dict(d, level)[key] = None
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert key in str(excinfo.value)


@pytest.mark.parametrize("level,key", OPTIONAL)
def test_optional_key_removed_takes_default(level, key):
    original = make_conversation()
    d = conv_records.to_dict(original)
    del target_dict(d, level)[key]
    result = conv_records.conversation_from_dict(d)

    default = [] if key in ("participants", "messages") and level == "conversation" else None
    assert field(target_obj(result, level), key) == default

    expected = copy.deepcopy(original)
    setattr(target_obj(expected, level), key, [] if default == [] else None)
    assert result == expected


@pytest.mark.parametrize("level,key", OPTIONAL_NULLABLE)
def test_optional_key_none_takes_none(level, key):
    original = make_conversation()
    d = conv_records.to_dict(original)
    target_dict(d, level)[key] = None
    result = conv_records.conversation_from_dict(d)

    assert field(target_obj(result, level), key) is None

    expected = copy.deepcopy(original)
    setattr(target_obj(expected, level), key, None)
    assert result == expected


@pytest.mark.parametrize("level,key", WRONG_TYPE)
def test_optional_string_key_set_to_number_raises(level, key):
    d = conv_records.to_dict(make_conversation())
    target_dict(d, level)[key] = 5
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert key in str(excinfo.value)