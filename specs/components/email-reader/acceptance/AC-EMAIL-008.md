# AC-EMAIL-008

Covers: R-EMAIL-002
Kind: generated-test

```gherkin
Given a file "y.mbox" with two messages from different senders, no display names in From, To "z@enron.com" and no Subject:
  (1) Message-ID "<a@y>", From "louise.kitchen@enron.com", X-From "Kitchen, Louise </O=ENRON/CN=LKITCHEN>", body "One"
  (2) Message-ID "<b@y>", From "thomas.meyers@enron.com", X-From "\"Thomas Meyers\" @ENRON", body "Two"
When read_email(path, "sources/y.mbox") is called
Then it returns two conversations, "<a@y>" and "<b@y>", each with title None
And the first conversation's first participant has display_name "Louise Kitchen"
  and the second conversation's first participant has display_name "Thomas Meyers"
```
