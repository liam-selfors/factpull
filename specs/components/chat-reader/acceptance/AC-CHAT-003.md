# AC-CHAT-003

Covers: R-CHAT-003
Kind: generated-test

```gherkin
Given users {"U1": "Ada"}
When slack_text("Hi <@U1>, see <#C2|ops> and <https://a.io/x?y=1&amp;z=2>; <!here> &lt;b&gt; <@U7|old> &amp;lt;", {"U1": "Ada"}) is called
Then it returns "Hi @Ada, see #ops and https://a.io/x?y=1&z=2; @here <b> @U7 &lt;"
```
