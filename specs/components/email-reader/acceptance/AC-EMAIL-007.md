# AC-EMAIL-007

Covers: R-EMAIL-002
Kind: generated-test

```gherkin
Given a file "x.eml" with Message-ID "<x@y>", From "louise.kitchen@enron.com", X-From "Louise Kitchen <IMCEANOTES-x@ENRON>",
  To "a@enron.com", X-To "Golden, Jeff", Subject "Plan", body "Hi"
When read_email(path, "sources/x.eml") is called
Then its participants are Participant("louise.kitchen@enron.com", "Louise Kitchen", "louise.kitchen@enron.com", None)
  and Participant("a@enron.com", "a@enron.com", "a@enron.com", None)
```
