# AC-LOAD-012

Covers: R-LOAD-007
Kind: generated-test

```gherkin
Given a real PostgreSQL server started, stopped and removed as AC-LOAD-011 states
  And tables public.a (id INTEGER PRIMARY KEY) holding (1), public.b (id INTEGER, a_id INTEGER,
  CONSTRAINT fk_a FOREIGN KEY to a) holding (1, 1), public.c (id INTEGER) holding no row,
  public.factpull_provenance (entity VARCHAR) holding one row, and public.mine (x INTEGER) holding (7)
When empty_tables(url, "public", [], ["a", "b", "c"]), then empty_tables(url, "public", ["c"], ["a", "b", "c"])
  and then empty_tables(url, "public", ["not_there"], ["a", "b", "c", "not_there"]) is called
Then each returns [] and every table holds the same rows as before

When a table public.remark (a_id INTEGER, CONSTRAINT fk_remark FOREIGN KEY to a) holding (1) is created
  and empty_tables(url, "public", ["a"], ["a", "b", "c"]) is called
Then it raises LoadError whose message contains "table public.remark refers to public.a (foreign key fk_remark)",
  and every table holds the same rows as before

When public.remark is dropped and empty_tables(url, "public", ["a"], ["a", "b", "c", "not_there"]) is called
Then it returns ["a", "b"], a, b, c and factpull_provenance hold no row, and public.mine still holds (7)

Given a postgres_url with a port nothing listens on
When empty_tables is called
Then it raises LoadError
```
