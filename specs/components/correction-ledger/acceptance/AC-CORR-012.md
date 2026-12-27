# AC-CORR-012

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given the directory d of AC-CORR-006 (runs rb1, rb2 for "b.eml" with content_hash "hb", and correction x1 in force)
And observation rows as in AC-CORR-006, after a person joined two facts, so their claim_key is "same|c1|c2":
  c1 (run rb1, "Alder" "value", value "1000", stated_value "10,000", correction_id "x1", claim_key "same|c1|c2");
  o2 (run rb2, "Alder contract" "contract_value", value "10,000", claim_key "same|c1|c2") (another reading of the
    corrected sentence);
  o9 (run rb2, source "b.eml", another message "m7", "Alder" "value", value "10,000", claim_key "same|c1|c2") (the other
    fact joined in, from another message)
When uncovered(d, rows, {"b.eml": "hb"}) is called
Then it returns one dict, for o2 (a join keeps the warning for the corrected sentence, and does not extend it to the
  other fact's statements)
```
