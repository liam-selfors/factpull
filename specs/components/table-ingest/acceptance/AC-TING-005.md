# AC-TING-005

Covers: R-TING-003
Kind: generated-test

```gherkin
Given people.json whose bytes are the JSON text [{"id": 1, "name": "Zo\ud83d"}, {"id": 2, "name": "Bo"}]
  (the escape written as the six characters backslash, "u", "d", "8", "3", "d")
  as a Source of kind "tree" with source_id "sources/people.json"
When read_tables([it]) is called
Then its one table's rows are [["1", "Zo\ufffd"], ["2", "Bo"]] in the column order of the table's columns "id" and "name"
And its replaced list is [["sources/people.json", 1, "pointer /0/name"]]

Given notes.log whose bytes are "2001-03-30 09:14:02 INFO caf\xc3\xa9 deal \xff approved\n"
  as a Source of kind "log" with source_id "sources/notes.log"
When read_tables([it]) is called
Then the first table's message cell is "café deal \ufffd approved"
And its replaced list is [["sources/notes.log", 1, "line 1, field message"]]

Given desk.csv whose text is "id,name\n1,Zo\n"
  as a Source of kind "table" with source_id "sources/desk.csv"
When read_tables([it]) is called
Then its replaced list is empty
```
