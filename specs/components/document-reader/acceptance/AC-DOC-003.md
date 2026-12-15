# AC-DOC-003

Covers: R-DOC-003
Kind: generated-test

```gherkin
Given the module document_reader
And a Word file "spec.docx" made with python-docx: docx.Document(), then
  add_heading("Final design", level=1), add_paragraph("The case is  plastic."), add_paragraph("   "),
  a table of 3 rows and 3 columns whose cells' text, row by row, is
    ["Part", "Choice", ""], ["Case", "plastic", "2"], ["Chip", "regular", ""],
  add_paragraph("Costs in euro."),
  a table of 1 row and 3 columns whose cells' text is ["only", "", "row"],
  saved to "spec.docx"
When read_document(path, "sources/spec.docx") is called
Then its title is "spec"
And its messages' (location, text) pairs are, in order,
  ("paragraph 1", "Final design"),
  ("paragraph 2", "The case is plastic."),
  ("table 1, row 2", "Part: Case; Choice: plastic; column 3: 2"),
  ("table 1, row 3", "Part: Chip; Choice: regular"),
  ("paragraph 3", "Costs in euro."),
  ("table 2, row 1", "only | row")
And its message ids are "sources/spec.docx#1" to "sources/spec.docx#6"

Given the same document with core_properties.title set to "Design  Report", saved to "spec2.docx"
When read_document is called on "spec2.docx"
Then its title is "Design Report"
```
