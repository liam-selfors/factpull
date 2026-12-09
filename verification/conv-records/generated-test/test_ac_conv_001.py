# hotdocs-criterion: sha256:c7790d2159b4a798b1500a08e2ea342cc1531afe56492c3f3f88db25742e611b
import conv_records


def test_message_to_dict_defaults_and_key_order():
    m = conv_records.Message(message_id="m1", conversation_id="c", sender="a", text="hi")
    d = conv_records.to_dict(m)
    expected = {
        "message_id": "m1",
        "conversation_id": "c",
        "sender": "a",
        "sent_at": None,
        "start_seconds": None,
        "end_seconds": None,
        "reply_to": None,
        "text": "hi",
        "location": None,
    }
    assert isinstance(d, dict)
    assert d == expected
    assert list(d.keys()) == list(expected.keys())


def test_conversation_list_fields_default_to_fresh_empty_lists():
    c1 = conv_records.Conversation(conversation_id="c", source_id="s", medium="chat")
    c2 = conv_records.Conversation(conversation_id="c", source_id="s", medium="chat")
    assert c1.participants == []
    assert c1.messages == []
    assert isinstance(c1.participants, list)
    assert isinstance(c1.messages, list)
    assert c1.participants is not c2.participants
    assert c1.messages is not c2.messages
    c1.participants.append(
        conv_records.Participant(participant_id="p", display_name="P")
    )
    c1.messages.append(
        conv_records.Message(message_id="m1", conversation_id="c", sender="p", text="hi")
    )
    assert c2.participants == []
    assert c2.messages == []