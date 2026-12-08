# AC-TAB-001

Covers: R-TAB-001
Kind: generated-test

```gherkin
Given a file "people.csv" whose bytes are the UTF-8 byte-order mark followed by
  "id;name;city\n1; Ada ;Paris\n\n;;\n2;\"Bo;b\";\n"
When read_table(path) is called
Then it returns Table(name="people", columns=["id", "name", "city"],
  rows=[["1", "Ada", "Paris"], ["2", "Bo;b", None]])
```
