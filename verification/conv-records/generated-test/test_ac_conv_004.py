# hotdocs-criterion: sha256:2833da9e7e449c05c9ec76f0ed66a945308e0f329016721c102d35e2c0c40c4d
import conv_records


def make_message(index, sent_at):
    return conv_records.Message(
        message_id="<m" + str(index) + "@example.com>",
        conversation_id="<c1@example.com>",
        sender="ada@example.com",
        sent_at=sent_at,
        text="message " + str(index),
    )


def make_messages(sent_ats):
    return [make_message(i, s) for i, s in enumerate(sent_ats)]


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