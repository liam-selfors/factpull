# hotdocs-criterion: sha256:3aee07fc4bbf2d92e329fbdafb8169ceb1ee79f0e21d9401921768710737d6f8
import chat_reader


def test_ac_chat_003_slack_text_converts_markup():
    users = {"U1": "Ada"}
    text = (
        "Hi <@U1>, see <#C2|ops> and <https://a.io/x?y=1&amp;z=2>; "
        "<!here> &lt;b&gt; <@U7|old> &amp;lt;"
    )
    expected = "Hi @Ada, see #ops and https://a.io/x?y=1&z=2; @here <b> @U7 &lt;"
    result = chat_reader.slack_text(text, users)
    assert result == expected