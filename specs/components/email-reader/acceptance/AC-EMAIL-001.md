# AC-EMAIL-001

Covers: R-EMAIL-001
Kind: generated-test

```gherkin
Given a file "q1.mbox" holding, in order, three messages separated by "From " lines:
  (1) Message-ID "<m1@x>", From "Ada Lovelace <Ada@Example.com>", To "bo@example.com",
      Date "Sat, 01 Mar 2025 10:00:00 +0100", Subject "Launch date", body "Ship Friday?\n\n-- \nAda";
  (2) Message-ID "<m3@x>", From "cy@example.com", To "ada@example.com", no Date header,
      Subject "Other", body "Unrelated";
  (3) Message-ID "<m2@x>", In-Reply-To "<m1@x>", References "<m1@x>", From "Bo <bo@example.com>",
      To "ada@example.com", Cc "cy@example.com", Date "Sat, 01 Mar 2025 09:30:00 +0000",
      Subject "RE: Re: Launch date", body "Yes.\n\nOn Sat, Ada wrote:\n> Ship Friday?"
When read_email(path, "sources/q1.mbox") is called
Then the first conversation's messages are, in order,
  Message(message_id="<m1@x>", conversation_id="<m1@x>", sender="ada@example.com",
    sent_at="2025-03-01T09:00:00Z", reply_to=None, text="Ship Friday?", location="message 1")
  and Message(message_id="<m2@x>", conversation_id="<m1@x>", sender="bo@example.com",
    sent_at="2025-03-01T09:30:00Z", reply_to="<m1@x>", text="Yes.", location="message 3")
  with start_seconds and end_seconds None

Given a file "notes.txt"
When read_email is called on it
Then it raises EmailReadError whose message contains "notes.txt"
```
