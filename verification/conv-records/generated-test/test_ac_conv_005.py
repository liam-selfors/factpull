# hotdocs-criterion: sha256:605fb6d567859db2b8de4979cf2f69be631beb140ecebfa10bf8e60ec2635305
import copy

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def valid_conversation_dict():
    return {
        "conversation_id": "c1",
        "source_id": "sources/standup.vtt",
        "medium": "meeting",
        "title": "Standup",
        "started_at": None,
        "participants": [
            {
                "participant_id": "ada",
                "display_name": "Ada Lovelace",
                "email": "ada@example.com",
                "handle": None,
            },
            {
                "participant_id": "bo",
                "display_name": "Bo",
                "email": None,
                "handle": None,
            },
        ],
        "messages": [
            {
                "message_id": "m1",
                "conversation_id": "c1",
                "sender": "ada",
                "sent_at": None,
                "start_seconds": 0.0,
                "end_seconds": 1.5,
                "reply_to": None,
                "text": "Morning all.",
                "location": "cue 1",
            },
            {
                "message_id": "m2",
                "conversation_id": "c1",
                "sender": "bo",
                "sent_at": None,
                "start_seconds": 2.0,
                "end_seconds": 4.0,
                "reply_to": None,
                "text": "Morning.",
                "location": "cue 2",
            },
        ],
    }


def test_valid_dict_is_accepted_as_baseline():
    conv = conv_records.conversation_from_dict(valid_conversation_dict())
    assert field(conv, "conversation_id") == "c1"


def test_boolean_start_seconds_raises_format_error_naming_key():
    d = valid_conversation_dict()
    d["messages"][0]["start_seconds"] = True
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "start_seconds" in str(excinfo.value)


def test_conversation_format_error_is_value_error():
    assert issubclass(conv_records.ConversationFormatError, ValueError)


def test_integer_and_float_seconds_are_accepted():
    d = valid_conversation_dict()
    d["messages"][0]["start_seconds"] = 1
    d["messages"][0]["end_seconds"] = 2.5
    original = copy.deepcopy(d)
    conv = conv_records.conversation_from_dict(d)
    messages = field(conv, "messages")
    first = messages[0]
    start = field(first, "start_seconds")
    end = field(first, "end_seconds")
    assert not isinstance(start, bool)
    assert start == 1
    assert end == 2.5
    assert d == original


def test_participant_positional_arguments_raise_type_error():
    with pytest.raises(TypeError):
        conv_records.Participant("p", "P")


def test_conversation_positional_arguments_raise_type_error():
    with pytest.raises(TypeError):
        conv_records.Conversation("c", "s", "email")