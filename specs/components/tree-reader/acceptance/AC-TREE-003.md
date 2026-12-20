# AC-TREE-003

Covers: R-TREE-002
Kind: generated-test

```gherkin
Given a file "orders.xml" containing
  "<?xml version=\"1.0\"?>\n<o:orders xmlns:o=\"urn:x\"><!-- c --><o:order id=\" 7 \"><customer> Acme </customer><item sku=\"A1\"/><item sku=\"B2\">two</item><memo/></o:order></o:orders>"
When read_tree(path) is called
Then it returns {"order": {"@id": "7", "customer": "Acme",
  "item": [{"@sku": "A1"}, {"@sku": "B2", "#text": "two"}], "memo": None}}

Given a file "note.xml" containing "<note lang=\"en\">Hi<b>x</b>tail</note>"
When read_tree(path) is called
Then it returns {"@lang": "en", "b": "x", "#text": "Hi"}

Given a file "one.xml" containing "<value> 3 </value>"
When read_tree(path) is called
Then it returns "3"
```
