# AC-BUILD-006

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace whose [model] provider is "none" and whose sources folder holds t.csv ("id\n1\n"), sub1/t.csv ("id\n2\n"),
  sub2/t.csv ("id\n3\n") and standup.vtt ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"),
  and whose DuckDB file already has tables t, t_2, t_3 (column id BIGINT), and every table the conversation model names,
  created by the test from the model that conversation-pipeline build_conversations returns for standup.vtt with model None and ledger_dir a fresh temporary directory,
  using DuckDB types VARCHAR for string, BIGINT for bigint, DECIMAL(p,s) for decimal(p,s) and TIMESTAMPTZ for timestamp_tz
When main(["build", "--workspace", w]) is called with the fake dmt
Then it returns 0, stdout's first lines start with "Read 3 table(s) from 3 source(s)", "Read 1 conversation(s) with 1 message(s)",
  "Discrepancies: 0 open, 0 accepted, 0 resolved" and "Model: <3 + E> entities, ", where <E> is the number of entity
  types in that conversation model,
  the tables t, t_2 and t_3 hold one row each, and main.message holds one row whose text is "We ship Friday."
```
