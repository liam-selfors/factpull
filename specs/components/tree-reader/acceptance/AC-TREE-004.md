# AC-TREE-004

Covers: R-TREE-003
Kind: generated-test

```gherkin
Given a file "data.yaml" containing "a: 1"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "unsupported"

Given a file "bomb.xml" containing
  "<!DOCTYPE r [<!ENTITY a \"aaaa\"><!ENTITY b \"&a;&a;\">]><r>&b;</r>"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "entity"

Given a file "ext.xml" containing
  "<!DOCTYPE r [<!ENTITY x SYSTEM \"file:///etc/passwd\">]><r>&x;</r>"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "entity"

Given a file "broken.xml" containing "<r><a></r>"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "invalid XML"
```
