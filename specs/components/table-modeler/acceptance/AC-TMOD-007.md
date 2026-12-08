# AC-TMOD-007

Covers: R-TMOD-004
Kind: generated-test

```gherkin
Given an empty temporary directory d, which has no gen subdirectory,
  and a TableProfile "a" built directly with primary_key ["a_id"] and one column a_id integer not nullable
When build_model([profile], [], repo_root=d) is called
Then it returns a LogicalModel whose only entity type is named "a",
  because the dependencies were loaded from the tool root (the parent of the gen directory holding table_modeler.py)

Given a fresh module object loaded by path from the tool root's gen/fp-records/fp_records.py
  and stored as sys.modules["fp_records"] just before the call
When build_model([profile], []) is called
Then sys.modules["fp_records"] is still that same module object
  and the returned value is an instance of that module's LogicalModel
```
