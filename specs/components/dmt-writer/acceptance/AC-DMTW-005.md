# AC-DMTW-005

Covers: R-DMTW-001
Kind: generated-test

```gherkin
Given a LogicalModel with entity types "tttttttttttttttttttttttttttttttttttttttt" (field id, primary key) and "u" (field id, primary key),
  and a relationship named "rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr" from "tttttttttttttttttttttttttttttttttttttttt" field id to "u" field id
When model_document(model, "main") is called
Then the foreign key on "tttttttttttttttttttttttttttttttttttttttt" is named "fk_tttttttttttttttttttttttttttttttttttttttt_rrrrrrrrrr_7adf2d0c" (63 characters),
  the hash being the first 8 hex characters of the SHA-256 of "fk_tttttttttttttttttttttttttttttttttttttttt_rrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrr"
```
