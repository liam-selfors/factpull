# AC-TDEC-001

Covers: R-TDEC-001
Kind: generated-test

Each row gives `data` as a Python bytes literal; `decode(data, "f")` returns the text and records
the encoding (`reads()[-1][2]` after `reset_reads()`, or no record for `utf-8`).

```gherkin
Given reset_reads() was called before each row
When decode(data, "f") is called for each row
Then it returns the text and the encoding of that row:
  | data                                               | text                     | encoding  |
  | b"Jos\xc3\xa9 owns it\n"                           | "José owns it\n"         | utf-8     |
  | b"\xef\xbb\xbfJos\xc3\xa9"                          | "José"                   | utf-8     |
  | b"\xff\xfeJ\x00o\x00s\x00\xe9\x00"                 | "José"                   | utf-16-le |
  | b"\xfe\xff\x00J\x00o\x00s\x00\xe9"                 | "José"                   | utf-16-be |
  | b"\xff\xfeA\x00\x00\xd8B\x00C"                      | "A\ud800B\udc43"         | utf-16-le |
  | b"J\x00o\x00s\x00\xe9\x00 \x00i\x00t\x00"          | "José it"                | utf-16-le |
  | b"\x00J\x00o\x00s\x00\xe9\x00 \x00i\x00t"          | "José it"                | utf-16-be |
  | b"J\x00o\x00"                                      | "J\x00o\x00"             | utf-8     |
  | b"Jos\xe9 owns it\n"                               | "José owns it\n"         | cp1252    |
  | b"Bruno Reni\xe9"                                  | "Bruno Renié"            | cp1252    |
  | b"Price \x80 5, ok \x81"                           | "Price € 5, ok \udc81"   | cp1252    |
  | b"half emoji \xf0\x9f"                             | "half emoji \udcf0\udc9f" | utf-8     |
  | b"caf\xc3\xa9 and Jos\xc3"                         | "café and Jos\udcc3"     | utf-8     |
  | b"caf\xc3\xa9 cr\xc3\xa8me \xff end"                | "café crème \udcff end"  | utf-8     |
  | b"caf\xc3\xa9 \xff\xfe end"                         | "caf\u00c3\u00a9 \u00ff\u00fe end" | cp1252 |
```
