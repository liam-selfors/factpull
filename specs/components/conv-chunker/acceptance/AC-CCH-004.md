# AC-CCH-004

Covers: R-CCH-004
Kind: generated-test

```gherkin
When label is called with "message 12", "help/2019-01-02.json message 185", "page 3, paragraph 2", "paragraph 7",
  "table 2, row 5", "00:01:02.500", "message board" and None
Then it returns "", "help/2019-01-02.json", "page 3", "", "", "00:01:02.500", "message board" and ""

Given conversations A and B of AC-CCH-001
When render([A, B]) is called
Then the text is "== Launch (email)\nAda 2025-03-01T09:00:00Z: Ship Friday?\nbo@x: Yes.\n\n== c2 (chat)\n[g/d.json] slack:U1: ok\n"
  and each span covers its message's whole line
And chunk_conversations([A, B], max_chars=40) returns chunks whose (start, end) are (0, 18), (18, 57), (57, 69) and
  (69, 106): with S = 66, the line "Ada 2025-03-01T09:00:00Z: Ship Friday?\n" and the empty line end segments, the
  header of c2 starts one, and the first segment is packed into two chunks
And chunk_conversations([A, B]) returns two chunks, (0, 69) and (69, 106): the header of c2 starts a segment
And chunk_conversations([A, B], layout=3) raises ValueError
```
