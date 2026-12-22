# AC-DMTW-006

Covers: R-DMTW-003
Kind: generated-test

```gherkin
Given any one-entity LogicalModel, an empty temporary project_dir and
  postgres_url "postgresql://app@db.internal:5433/crm"
  And write_project(model, project_dir, "postgres", "", postgres_url) has been called
  And a function read(password) that renders the text of profiles.yml with
  jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False, keep_trailing_newline=True),
  with env_var(name, default=None) in the context returning password for the
  name "FACTPULL_PG_PASSWORD", or default when password is None, and returns
  yaml.safe_load of the rendered text
When read is called with each of these passwords, built in the test:
  an empty string, one apostrophe, one double quote, one backslash,
  a backslash followed by "x22", two backslashes followed by a double quote,
  "a#b", " # b", "a: b", "{{ x }}", "{% raw %}", "{# c", "}}", "1234", "null",
  " a ", "- a", a string with a line feed, a carriage return and a tab,
  the characters U+0001, U+0085 and U+2028, U+00DF, and U+1F600
Then each time the result's factpull.outputs.dev is
  {"type": "postgres", "host": "db.internal", "port": 5433, "user": "app",
  "password": <that password, a str>, "dbname": "crm", "schema": "public"}
  and read(None) has the password ""

Given two calls of write_project with the same postgres arguments
When both profiles.yml files are read
Then they are byte-identical and hold the line
  '      password: "' + the interface's password template + '"' exactly once
```
