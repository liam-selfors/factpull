# AC-BUILD-031

Covers: R-BUILD-009
Kind: generated-test

```gherkin
Given a workspace whose only source is people.json, whose bytes are the JSON text
  [{"id": 1, "name": "Zo\ud83d"}, {"id": 2, "name": "Bo"}]
  (the escape written as the six characters backslash, "u", "d", "8", "3", "d"),
  a fake dmt, and a DuckDB file in which the test has created main.people (id INTEGER, name VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0
And stderr holds the line
  "factpull: replaced 1 character(s) that are not valid text in sources/people.json, first at pointer /0/name"
And main.people holds exactly (1, 'Zo\ufffd') and (2, 'Bo')

Given a workspace whose factpull.toml sets provider "none", a fake dmt, and whose only source is chat.zip,
  a Slack export the test builds with channels.json [{"id": "C1", "name": "general"}] and
  general/2023-11-14.json whose bytes are
  "[{\"type\": \"message\", \"user\": \"U1\", \"ts\": \"1700000000.000100\", \"text\": \"Ship \xff Friday\"}]"
When main(["build", "--workspace", w]) is called
Then, whatever it returns, stdout holds the line
  "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
And stderr holds the line
  "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, first at general/2023-11-14.json message 1"
And stderr holds no line starting "factpull: skipped"
```
