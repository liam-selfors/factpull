# hotdocs-criterion: sha256:3108df4b5bf4c9e12cf8391ee5d20829524e7a82d8f6b8c5007f3080fd876d29
import conv_records


def _msg(i, sent_at):
    return conv_records.Message(
        message_id="<m" + str(i) + "@example.com>",
        conversation_id="<c1@example.com>",
        sender="ada@example.com",
        sent_at=sent_at,
        text="message " + str(i),
    )


def test_started_at_returns_earliest_non_null_sent_at():
    messages = [
        _msg(1, None),
        _msg(2, "2025-03-02T08:00:00Z"),
        _msg(3, "2025-03-01T23:59:59Z"),
        _msg(4, None),
    ]
    assert conv_records.started_at(messages) == "2025-03-01T23:59:59Z"


def test_started_at_all_none_returns_none():
    messages = [_msg(1, None), _msg(2, None), _msg(3, None)]
    assert conv_records.started_at(messages) is None


def test_started_at_empty_list_returns_none():
    assert conv_records.started_at([]) is None