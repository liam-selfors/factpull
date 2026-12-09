# AC-EMAIL-003

Covers: R-EMAIL-003
Kind: generated-test

```gherkin
Given an email body with CRLF line ends, extra blank lines, a quote and a forwarded original
When clean_body("Hi team,\r\n\r\n\r\n\r\nPlan is set.  \r\n  > old quote\r\nThanks\r\n-----Original Message-----\r\nFrom: x") is called
Then it returns "Hi team,\n\nPlan is set.\nThanks"

When clean_body("Short\n--\nSig") is called
Then it returns "Short"

When html_to_text("<div>Price:&nbsp;<b>10&amp;nbsp;</b></div><script>x()</script><p>Line   two</p>a<br>b") is called
Then it returns a string whose lines, after dropping empty ones, are "Price: 10&nbsp;", "Line two", "a" and "b"
```
