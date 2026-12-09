# hotdocs-criterion: sha256:ec9d53398330a7bda5a5db107f92b2d5687eb9dedbc8b45d3e39582061b929a1
import copy
import dataclasses

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_conversation():
    ada = conv_records.Participant(participant_id="speaker:Ada", display_name="Ada")
    m1 = conv_records.Message(
        message_id="m1",
        conversation_id="c",
        sender="speaker:Ada",
        text="Yesterday I finished the parser.",
        start_seconds=0.0,
    )
    m2 = conv_records.Message(
        message_id="m2",
        conversation_id="c",
        sender="speaker:Ada",
        text="Today I will write tests.",
        start_seconds=4.5,
    )
    return conv_records.Conversation(
        conversation_id="c",
        source_id="sources/a.vtt",
        medium="meeting",
        title="Standup",
        participants=[ada],
        messages=[m1, m2],
    )


def test_round_trip_returns_equal_conversation_with_dataclass_children():
    conversation = make_conversation()
    original = copy.deepcopy(conversation)
    d = conv_records.to_dict(conversation)
    rebuilt = conv_records.conversation_from_dict(d)

    assert isinstance(rebuilt, conv_records.Conversation)
    assert rebuilt == original

    participants = field(rebuilt, "participants")
    messages = field(rebuilt, "messages")
    assert len(participants) == 1
    assert len(messages) == 2
    for p in participants:
        assert dataclasses.is_dataclass(p) and not isinstance(p, type)
        assert isinstance(p, conv_records.Participant)
    for m in messages:
        assert dataclasses.is_dataclass(m) and not isinstance(m, type)
        assert isinstance(m, conv_records.Message)
    assert [field(m, "start_seconds") for m in messages] == [0.0, 4.5]


def test_unknown_medium_raises_naming_medium():
    d = copy.deepcopy(conv_records.to_dict(make_conversation()))
    d["medium"] = "fax"
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "medium" in str(excinfo.value)


def test_missing_sender_raises_naming_sender():
    d = copy.deepcopy(conv_records.to_dict(make_conversation()))
    del d["messages"][0]["sender"]
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "sender" in str(excinfo.value)


def test_messages_wrong_type_raises_naming_messages():
    d = copy.deepcopy(conv_records.to_dict(make_conversation()))
    d["messages"] = "none"
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "messages" in str(excinfo.value)


def test_conversation_format_error_is_value_error():
    assert issubclass(conv_records.ConversationFormatError, ValueError)