# AC-CPIPE-005

Covers: R-CPIPE-004
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/b.vtt" (text/vtt, content_hash "h") holding
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5. Cost is $6.\n",
  an empty temporary directory d, and a stub call that records its arguments (system, prompt, schema, model, cache_dir) and returns,
    when schema["properties"] has "groups", {"groups": [{"members": [1, 2], "confidence": 0.9}]};
    when it has "links", {"links": []};
    otherwise {"facts": [{"kind": "attribute", "entity_type": "decision", "entity_name": "Price", "attribute": "amount",
      "value": "$5", "value_type": "string", "quote": "$5", "confidence": 0.9}, {"kind": "attribute", "entity_type": "decision",
      "entity_name": "Cost", "attribute": "amount", "value": "$6", "value_type": "string", "quote": "$6", "confidence": 0.9}]}
When build_conversations([source], model="m", call=stub, cache_dir=str(d/"llm"), ledger_dir=str(d/"led"),
  now="2026-12-10T10:00:00Z") is called
Then exactly one stub call had a schema with "groups", and it had model "m" and cache_dir str(d/"llm")
And the result's ledger has open 1 and open_by_kind {"value_conflict": 1}
```
