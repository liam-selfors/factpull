# AC-DOC-005

Covers: R-DOC-002
Kind: generated-test

Uses the `minimal_pdf` helper of `AC-DOC-002`, copied exactly into the test.

```gherkin
Given the module document_reader
And a file "p3.pdf" whose bytes are minimal_pdf([
    ["Twenty characters ok", "Fourteen char.", "next line", "Thirteen chr.", "last"],
    ["A question?", "In 2020-", "later we said hi!", "x"]])
When read_document(path, "p3.pdf") is called
Then its title is "p3"
And its messages' (location, text) pairs are, in order,
  ("page 1, paragraph 1", "Twenty characters ok Fourteen char. next line Thirteen chr."),
  ("page 1, paragraph 2", "last"),
  ("page 2, paragraph 1", "A question?"),
  ("page 2, paragraph 2", "In 2020- later we said hi! x")
```

The longest line of page 1 has 20 characters, so "Fourteen char." (14,
not less than 14) does not end its paragraph and "Thirteen chr." (13)
does; on page 2 the longest line has 17 characters, so "A question?"
(11) ends one and "later we said hi!" (17) does not. A `-` after a digit
is kept with a space.
