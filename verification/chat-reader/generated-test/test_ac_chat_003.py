# hotdocs-criterion: sha256:890d6e8a76792017cfb6a5d8d79732b80d544615b11145e1b90c1c2c6e8ebbd1
import chat_reader


def test_ac_chat_003_slack_text_converts_markup():
    users = {"U1": "Ada"}
    text = (
        "Hi <@U1>, see <#C2|ops> and <https://a.io/x?y=1&amp;z=2>; "
        "<!here> &lt;b&gt; <@U7|old> &amp;lt;"
    )
    result = chat_reader.slack_text(text, users)
    assert result == "Hi @Ada, see #ops and https://a.io/x?y=1&z=2; @here <b> @U7 &lt;"