# hotdocs-criterion: sha256:770241f3ee972d0fd92321f6d8a9e5af810550d65f51b814dfcb7afbfe189b29
import chat_reader


def test_ac_chat_003_slack_text_converts_markup():
    users = {"U1": "Ada"}
    text = (
        "Hi <@U1>, see <#C2|ops> and <https://a.io/x?y=1&amp;z=2>; "
        "<!here> &lt;b&gt; <@U7|old> &amp;lt;"
    )
    result = chat_reader.slack_text(text, {"U1": "Ada"})
    assert result == "Hi @Ada, see #ops and https://a.io/x?y=1&z=2; @here <b> @U7 &lt;"


def test_ac_chat_003_does_not_mutate_users():
    users = {"U1": "Ada"}
    chat_reader.slack_text("Hi <@U1>", users)
    assert users == {"U1": "Ada"}