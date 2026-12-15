# AC-DOC-001

Covers: R-DOC-001
Kind: generated-test

```gherkin
Given the module document_reader
And a file "notes.html" with the UTF-8 text
  "<html><head><title> Q1 \n Plan </title></head><body><p>Ship on <b>Friday</b>.</p><p>Bo owns it.</p></body></html>"
When read_document(path, "sources/notes.html") is called
Then it returns a Conversation equal to
  Conversation(conversation_id="sources/notes.html", source_id="sources/notes.html", medium="document",
    title="Q1 Plan", started_at=None,
    participants=[Participant(participant_id="document:sources/notes.html", display_name="document", email=None, handle=None)],
    messages=[
      Message(message_id="sources/notes.html#1", conversation_id="sources/notes.html",
        sender="document:sources/notes.html", sent_at=None, start_seconds=None, end_seconds=None,
        reply_to=None, text="Ship on Friday.", location="paragraph 1"),
      Message(message_id="sources/notes.html#2", conversation_id="sources/notes.html",
        sender="document:sources/notes.html", sent_at=None, start_seconds=None, end_seconds=None,
        reply_to=None, text="Bo owns it.", location="paragraph 2")])
And its participants and messages are conv-records Participant and Message instances

Given a file "plain.HTM" with the text "<body><p>x</p></body>"
When read_document(path, "plain.HTM") is called
Then its title is "plain" and its one message has text "x"

When collapse is called with " a \n\t b " and with "  "
Then it returns "a b" and ""

Given a file "a.txt" with the text "hello"
When read_document is called on it
Then it raises DocumentReadError whose message contains "a.txt"

Given a file "empty.html" with the text "<html><body><script>var x = 1;</script><p>   </p></body></html>"
When read_document is called on it
Then it raises DocumentReadError whose message contains "empty.html"

Given a file "bad.docx" whose bytes are b"not a zip file"
When read_document is called on it
Then it raises DocumentReadError whose message contains "bad.docx"

Given a file "missing.pdf" that does not exist
When read_document is called on it
Then it raises DocumentReadError whose message contains "missing.pdf"
```
