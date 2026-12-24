# AC-BUILD-031

Covers: R-BUILD-009
Kind: generated-test

```gherkin
Given a workspace whose only source is items.json, whose bytes are the JSON text
  [{"id": 1, "sku": "A1\ud83d"}, {"id": 2, "sku": "B2"}]
  (the escape written as the six characters backslash, "u", "d", "8", "3", "d"),
  a fake dmt, and a DuckDB file in which the test has created main.items (id INTEGER, sku VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0
And stderr holds the line
  "factpull: replaced 1 character(s) that are not valid text in sources/items.json, first at pointer /0/sku"
And main.items holds exactly (1, 'A1\ufffd') and (2, 'B2')

Given a workspace whose factpull.toml sets provider "none", a fake dmt, and whose only source is chat.zip,
  a Slack export the test builds with channels.json [{"id": "C1", "name": "general"}] and
  general/2023-11-14.json whose bytes are
  "[{\"type\": \"message\", \"user\": \"U1\", \"ts\": \"1700000000.000100\", \"text\": \"Caf\xc3\xa9 ship \xff Friday\"}]"
When main(["build", "--workspace", w]) is called
Then, whatever it returns, stdout holds the line
  "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
And stderr holds the line
  "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, first at general/2023-11-14.json message 1"
And stderr holds no line starting "factpull: skipped"

Given a workspace whose sources are t.csv, whose bytes are "id,city\n1,Montr\xe9al\n" (cp1252), and u.csv, whose bytes
  are the text "id,city\n2,Québec\n" in UTF-16 LE after the mark "\xff\xfe", a fake dmt, and a DuckDB file in which the
  test has created main.t (id INTEGER, city VARCHAR) and main.u (id INTEGER, city VARCHAR)
When main(["build", "--workspace", w]) is called
Then stderr holds the lines "factpull: read sources/t.csv as cp1252" and "factpull: read sources/u.csv as utf-16-le",
  in that order, and no line starting "factpull: replaced"
And main.t holds exactly (1, 'Montréal') and main.u holds exactly (2, 'Québec')
```
