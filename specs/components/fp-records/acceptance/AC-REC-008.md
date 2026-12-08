# AC-REC-008

Covers: R-REC-003
Kind: generated-test

```gherkin
Given two Facts, the second with value "Zürich"
When write_facts(facts, path) is called
Then the file's bytes are, as UTF-8, the two lines
  json.dumps(to_dict(f), ensure_ascii=False) + "\n" in order, and
  "Zürich" appears unescaped

Given an empty list
When write_facts([], path) and read_facts(path) are called
Then the file is empty and read_facts returns []

Given a facts file with a fact line, a line of three spaces, an empty line
  and a second fact line
When read_facts(path) is called
Then it returns the two facts
```
