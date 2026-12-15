# AC-DOC-004

Covers: R-DOC-004
Kind: generated-test

```gherkin
Given the module document_reader
And a file "page.html" with the UTF-8 text
  "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><style>p{}</style></head>\n<body><nav><p>Home</p></nav><h1>Remote  control</h1>\n<div class=\"intro\">Made by <b>Real Reactions</b><!-- draft --></div>\n<p hidden>secret</p><p aria-hidden=\"true\">also hidden</p>\n<ul><li>Case: plastic<ul><li>yellow</li></ul></li><li>Chip:<br>regular</li></ul>\n<table><tr><th>Part</th><th>Cost</th></tr><tr><td>Case</td><td>2 <table><tr><td>inner</td></tr></table></td></tr><tr><td></td><td></td></tr></table>\n<script>var x=1;</script><footer><p>Contact us</p></footer>\n<div><div>Total: 12.5 euro</div></div>\n</body></html>\n"
When read_document(path, "sources/page.html") is called
Then its title is "Remote control"
And its messages' (location, text) pairs are, in order,
  ("paragraph 1", "Remote control"),
  ("paragraph 2", "Made by Real Reactions"),
  ("paragraph 3", "Case: plastic"),
  ("paragraph 4", "yellow"),
  ("paragraph 5", "Chip: regular"),
  ("table 1, row 2", "Part: Case; Cost: 2"),
  ("table 2, row 1", "inner"),
  ("paragraph 6", "Total: 12.5 euro")

Given a file "box.html" with the text
  "<title>Box</title><table><tr><th colspan=\"2\">Ada</th></tr><tr><th>Born</th><td>1815</td></tr></table>"
When read_document(path, "box.html") is called
Then its messages' (location, text) pairs are ("table 1, row 1", "Ada") and ("table 1, row 2", "Born | 1815")
```
