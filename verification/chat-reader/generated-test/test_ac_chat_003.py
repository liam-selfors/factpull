# hotdocs-criterion: sha256:891bce0e9cbbe443a9f13426f4963bcaf63bc4e0f7260e9e3af97f6a309f5d1f
import chat_reader


def test_ac_chat_003_slack_text_converts_markup():
    users = {"U1": "Ada"}
    text = (
        "Hi <@U1>, see <#C2|ops> and <https://a.io/x?y=1&amp;z=2>; "
        "<!here> &lt;b&gt; <@U7|old> &amp;lt;"
    )
    expected = "Hi @Ada, see #ops and https://a.io/x?y=1&z=2; @here <b> @U7 &lt;"
    assert chat_reader.slack_text(text, users) == expected