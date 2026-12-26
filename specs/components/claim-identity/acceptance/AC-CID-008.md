# AC-CID-008

Covers: R-CID-003
Kind: generated-test

```gherkin
Given a ledger (fact-ledger) with runs r1 and r2 of source "s" and entity observations o1 (r1) and o2 (r2) of
    project "Alpha", claim_key from fact-ledger claim_key
And a ledger directory d whose claims.jsonl first line is a valid record for o1, and whose second line is
    '{"observation_id": "o2", "claim_id": "c2"}' followed by "\n" (a JSON object without all five fields), and whose
    third line is a valid record for o2
When assign(ledger, d) is called
Then it raises RegistryError whose message is "cannot read <d>/claims.jsonl line 2: not a claim record; restore it
  from a backup or remove the file to number the claims afresh", and claims.jsonl is unchanged

Given instead project "Café Alpha" for o1 and o2, and claims.jsonl holding only o1's valid record, written without
  its final "\n"
When assign(ledger, d) is called
Then that line is removed and o1 is registered again: claims.jsonl then holds two lines, o1's record and o2's,
  each exactly json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n", so the file's text contains
  "entity|project|café alpha" with "é" as is, and no "\\u00e9"

Given two attribute observations x and y of project "Alpha", attribute "cost", value "10", in different runs of
    source "s", with claim keys "k1" and "k2", and sources {x's run: "s", y's run: "s"}
When score(x, y, sources) is called with both evidence locations {"start": 0, "end": 5}
Then it returns 4 (1, plus 1 for the overlapping spans, plus 1 for the slot, plus 1 for the value)
When score is called with x's location {"start": 0, "end": None}
Then it returns 3 (a span needs both bounds)
```
