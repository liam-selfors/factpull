# AC-EMAIL-002

Covers: R-EMAIL-002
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
Then it returns two conversations, in order "<m1@x>" then "<m3@x>"
And the first has source_id "sources/q1.mbox", medium "email", title "Launch date",
  started_at "2025-03-01T09:00:00Z", and participants, in order,
  Participant("ada@example.com", "Ada Lovelace", "ada@example.com", None),
  Participant("bo@example.com", "Bo", "bo@example.com", None) and
  Participant("cy@example.com", "cy@example.com", "cy@example.com", None)
And the second has title "Other", started_at None and one message with sent_at None
```
