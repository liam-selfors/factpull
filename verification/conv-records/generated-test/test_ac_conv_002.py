# hotdocs-criterion: sha256:1108919696b82e6cebd870100422243082c2995f5fafdaa93de8d73590135f4b
import copy
import dataclasses

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_conversation():
    participant = conv_records.Participant(
        participant_id="speaker:Ada",
        display_name="Ada",
    )
    m1 = conv_records.Message(
        message_id="m1",
        conversation_id="c",
        sender="speaker:Ada",
        start_seconds=0.0,
        text="Hello everyone.",
    )
    m2 = conv_records.Message(
        message_id="m2",
        conversation_id="c",
        sender="speaker:Ada",
        start_seconds=4.5,
        text="Let's begin the standup.",
    )
    return conv_records.Conversation(
        conversation_id="c",
        source_id="sources/a.vtt",
        medium="meeting",
        title="Standup",
        participants=[participant],
        messages=[m1, m2],
    )


@pytest.fixture
def conversation():
    return build_conversation()


@pytest.fixture
def base_dict(conversation):
    return conv_records.to_dict(conversation)


def test_round_trip_returns_equal_conversation_with_dataclass_children(conversation, base_dict):
    result = conv_records.conversation_from_dict(copy.deepcopy(base_dict))

    assert isinstance(result, conv_records.Conversation)
    assert result == build_conversation()
    assert result == conversation

    participants = field(result, "participants")
    messages = field(result, "messages")
    assert isinstance(participants, list)
    assert isinstance(messages, list)
    assert len(participants) == 1
    assert len(messages) == 2
    for p in participants:
        assert dataclasses.is_dataclass(p) and not isinstance(p, type)
        assert isinstance(p, conv_records.Participant)
    for m in messages:
        assert dataclasses.is_dataclass(m) and not isinstance(m, type)
        assert isinstance(m, conv_records.Message)

    assert field(participants[0], "participant_id") == "speaker:Ada"
    assert field(participants[0], "display_name") == "Ada"
    assert field(messages[0], "start_seconds") == 0.0
    assert field(messages[1], "start_seconds") == 4.5
    assert field(messages[0], "sender") == "speaker:Ada"
    assert field(messages[1], "sender") == "speaker:Ada"


def test_medium_document_is_accepted(base_dict):
    d = copy.deepcopy(base_dict)
    d["medium"] = "document"
    result = conv_records.conversation_from_dict(d)
    assert isinstance(result, conv_records.Conversation)
    assert field(result, "medium") == "document"


def test_medium_not_in_media_raises(base_dict):
    d = copy.deepcopy(base_dict)
    d["medium"] = "fax"
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "medium" in str(excinfo.value)


def test_missing_message_sender_raises(base_dict):
    d = copy.deepcopy(base_dict)
    del d["messages"][0]["sender"]
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "sender" in str(excinfo.value)


def test_messages_not_a_list_raises(base_dict):
    d = copy.deepcopy(base_dict)
    d["messages"] = "none"
    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.conversation_from_dict(d)
    assert "messages" in str(excinfo.value)


def test_conversation_format_error_is_value_error():
    assert issubclass(conv_records.ConversationFormatError, ValueError)