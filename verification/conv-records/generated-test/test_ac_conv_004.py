# hotdocs-criterion: sha256:e6d89aec2ad1354c7715e9c4c729f67a59bfd24001e6f70dd2cd7f7cce614217
import conv_records


def make_message(index, sent_at):
    return conv_records.Message(
        message_id="<m" + str(index) + "@example.com>",
        conversation_id="<m0@example.com>",
        sender="ada@example.com",
        sent_at=sent_at,
        text="message " + str(index),
    )


def test_started_at_returns_earliest_non_null_sent_at():
    messages = [
        make_message(1, None),
        make_message(2, "2025-03-02T08:00:00Z"),
        make_message(3, "2025-03-01T23:59:59Z"),
        make_message(4, None),
    ]
    assert conv_records.started_at(messages) == "2025-03-01T23:59:59Z"


def test_started_at_returns_none_when_all_sent_at_are_none():
    messages = [make_message(1, None), make_message(2, None)]
    assert conv_records.started_at(messages) is None


def test_started_at_returns_none_for_empty_list():
    assert conv_records.started_at([]) is None