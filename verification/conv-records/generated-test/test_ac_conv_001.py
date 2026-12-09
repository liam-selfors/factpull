# hotdocs-criterion: sha256:8275ff53d09a655adcceb91c6968fcb079f6b34c94ddef396413ca3c8b8b6110
import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_message_to_dict_fields_defaults_and_key_order():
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
    assert list(d.keys()) == [
        "message_id",
        "conversation_id",
        "sender",
        "sent_at",
        "start_seconds",
        "end_seconds",
        "reply_to",
        "text",
        "location",
    ]


def test_conversation_list_defaults_are_fresh_empty_lists():
    c1 = conv_records.Conversation(conversation_id="c", source_id="s", medium="chat")
    c2 = conv_records.Conversation(conversation_id="c", source_id="s", medium="chat")

    p1 = field(c1, "participants")
    m1 = field(c1, "messages")
    p2 = field(c2, "participants")
    m2 = field(c2, "messages")

    assert isinstance(p1, list) and p1 == []
    assert isinstance(m1, list) and m1 == []
    assert isinstance(p2, list) and p2 == []
    assert isinstance(m2, list) and m2 == []

    assert p1 is not p2
    assert m1 is not m2
    assert p1 is not m1

    p1.append(conv_records.Participant(participant_id="x", display_name="X"))
    m1.append(conv_records.Message(message_id="m1", conversation_id="c", sender="x", text="hi"))
    assert field(c2, "participants") == []
    assert field(c2, "messages") == []