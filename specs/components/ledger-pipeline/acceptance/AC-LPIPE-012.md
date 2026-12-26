# AC-LPIPE-012

Covers: R-LPIPE-007
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form; evidence location start 0 end 1, confidence 0.9; other fields None):
    a1 attribute contract "Alder" attribute "value" value "1000", quote "Alder is 1,000." (evidence source_id "a.eml");
    b1 the same with value "10000", quote "The Alder contract is 10,000." (evidence source_id "b.eml")
  and extractions {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]} and
    {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]}, and an empty ledger directory d
When record_and_detect(those extractions, {"a.eml": "h1", "b.eml": "h2"}, ledger_dir=d, model_name="m",
    now="2026-12-26T10:00:00Z") is called
Then the claim row for "attribute|contract|alder|value" is open as a value_conflict

Given d's corrections.jsonl then gets one record (correction-ledger form): correction_id "x1", at "2026-12-26T11:00:00Z",
  action "corrected", actor "person:liam", note "per invoice", verb "source_wrong", value "1000", target
  {"kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote": "The Alder contract is 10,000.",
  "stated_value": "10000", "entity_name": "Alder", "attribute": "value", "entity_type": None}
When the same call is made with now "2026-12-26T12:00:00Z" and correct=lambda led: <correction-ledger apply(led,
    {"a.eml": "h1", "b.eml": "h2"}, correction-ledger read(d))> (correction-ledger from the tool root's gen/)
Then the claim row's current_value is "1000", the value_conflict gets a "closed" event whose note is
  "source corrected: x1", and its corrections are [<the status row of x1 with status "applied">]
And the observation batch's row for b1 has value "1000", stated_value "10000" and correction_id "x1"
And d's observations.jsonl still holds b1 with value "10000"
```
