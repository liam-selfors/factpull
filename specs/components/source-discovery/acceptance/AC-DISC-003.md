# AC-DISC-003

Covers: R-DISC-002
Kind: generated-test

```gherkin
Given a workspace w with w/sources/a.csv, and a second temporary directory o, outside w, holding o/b.txt
When discover([w/sources, w/sources/a.csv, o/b.txt], [], w) is called
Then it returns two Sources: "sources/a.csv" once, and one whose source id
  is o/b.txt's absolute path with "/" separators
```
