# hotdocs-criterion: sha256:fe41aec3a9cd6cafafa938810978108cf406f3cdc1b7cf65e2105ce4b9db80f1
import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_messages(sent_ats):
    messages = []
    for i, sent_at in enumerate(sent_ats, start=1):
        messages.append(
            {
                "message_id": "<m" + str(i) + "@example.com>",
                "conversation_id": "<m1@example.com>",
                "sender": "ada@example.com",
                "sent_at": sent_at,
                "start_seconds": None,
                "end_seconds": None,
                "reply_to": None,
                "text": "message " + str(i),
                "location": "message " + str(i),
            }
        )
    conv = conv_records.conversation_from_dict(
        {
            "conversation_id": "<m1@example.com>",
            "source_id": "sources/q1.mbox",
            "medium": "email",
            "title": "Launch date",
            "started_at": None,
            "participants": [
                {
                    "participant_id": "ada@example.com",
                    "display_name": "Ada Lovelace",
                    "email": "ada@example.com",
                    "handle": None,
                }
            ],
            "messages": messages,
        }
    )
    built = list(field(conv, "messages"))
    assert len(built) == len(sent_ats)
    return built


def test_started_at_returns_earliest_non_null_sent_at():
    messages = make_messages(
        [None, "2025-03-02T08:00:00Z", "2025-03-01T23:59:59Z", None]
    )
    assert conv_records.started_at(messages) == "2025-03-01T23:59:59Z"


def test_started_at_all_none_returns_none():
    messages = make_messages([None, None, None])
    assert conv_records.started_at(messages) is None


def test_started_at_empty_list_returns_none():
    assert conv_records.started_at([]) is None