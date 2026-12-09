# hotdocs-criterion: sha256:29cc912645ca4fa3506e159f938b88b275287fe134ff4bfcbd48e48cda561262
"""AC-CONV-005: conversation_from_dict type checks on seconds and kw-only constructors."""

import copy

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _valid_dict():
    return {
        "conversation_id": "conv-1",
        "source_id": "sources/standup.vtt",
        "medium": "meeting",
        "title": "Standup",
        "started_at": None,
        "participants": [
            {
                "participant_id": "ada",
                "display_name": "Ada Lovelace",
                "email": None,
                "handle": None,
            }
        ],
        "messages": [
            {
                "message_id": "m1",
                "conversation_id": "conv-1",
                "sender": "ada",
                "sent_at": None,
                "start_seconds": None,
                "end_seconds": None,
                "reply_to": None,
                "text": "Good morning.",
                "location": "cue 1",
            }
        ],
    }


def test_boolean_start_seconds_raises_format_error_naming_key():
    d = _valid_dict()
    d["messages"][0]["start_seconds"] = True
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "start_seconds" in str(excinfo.value)


def test_boolean_start_seconds_error_is_value_error():
    d = _valid_dict()
    d["messages"][0]["start_seconds"] = True
    with pytest.raises(ValueError):
        conv_records.conversation_from_dict(d)


def test_numeric_seconds_are_accepted():
    d = _valid_dict()
    d["messages"][0]["start_seconds"] = 1
    d["messages"][0]["end_seconds"] = 2.5
    conv = conv_records.conversation_from_dict(copy.deepcopy(d))
    messages = field(conv, "messages")
    first = messages[0]
    start = field(first, "start_seconds")
    end = field(first, "end_seconds")
    assert not isinstance(start, bool)
    assert start == 1
    assert end == 2.5


def test_participant_positional_arguments_raise_type_error():
    with pytest.raises(TypeError):
        conv_records.Participant("p", "P")


def test_conversation_positional_arguments_raise_type_error():
    with pytest.raises(TypeError):
        conv_records.Conversation("c", "s", "email")