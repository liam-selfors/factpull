# AC-EMAIL-004

Covers: R-EMAIL-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a file "one.eml" with
  Message-ID "<a@x>", From "ada@example.com", Subject "Fwd: FW: Hello", and only an HTML body "<p>Hi <i>there</i></p>"
When read_email(path, "sources/one.eml", repo_root=r) is called
Then it returns one conversation with conversation_id "<a@x>", title "Hello", and one message whose text is "Hi there",
  because conv-records was loaded from the tool root (the parent of the gen directory holding email_reader.py)
```
