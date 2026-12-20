# AC-CPIPE-005

Covers: R-CPIPE-004
Kind: generated-test

```gherkin
Given sources (types.SimpleNamespace with source_id, path, media_type "text/vtt" and content_hash) "sources/b.vtt"
    (content_hash "hb") holding "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n" and "sources/c.vtt"
    (content_hash "hc") holding "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n",
  an empty temporary directory d, and a stub call that records its arguments (system, prompt, schema, model, cache_dir) and returns,
    when schema["properties"] has "groups", {"groups": [{"members": [1, 2], "confidence": 0.9}]} (claim-matcher's
      alignment call, whose numbered lines are the attribute claims, so 1 and 2 are Price.amount and Cost.amount);
    when it has "links", {"links": []}; when it has "pairs", {"pairs": []}; when it has "checks", {"checks": []};
    otherwise, when the prompt contains "Price", {"facts": [{"kind": "attribute", "entity_type": "decision",
      "entity_name": "Price", "attribute": "amount", "value": "$5", "value_type": "string", "quote": "$5", "confidence": 0.9}]},
    and else {"facts": [{"kind": "attribute", "entity_type": "decision", "entity_name": "Cost", "attribute": "amount",
      "value": "$6", "value_type": "string", "quote": "$6", "confidence": 0.9}]}
When build_conversations(sources, model="m", call=stub, cache_dir=str(d/"llm"), ledger_dir=str(d/"led"),
  now="2026-12-10T10:00:00Z") is called
Then exactly one stub call had a schema with "groups", and it had model "m" and cache_dir str(d/"llm")
And the result's ledger has open 1 and open_by_kind {"value_conflict": 1}
  (the merged claim's two sources each stand by a different value)
```
