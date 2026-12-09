# AC-CPIPE-003

Covers: R-CPIPE-003
Kind: generated-test

```gherkin
Given sources (types.SimpleNamespace with source_id, path, media_type):
    "sources/b.vtt" (text/vtt) holding "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
    "sources/a.csv" (text/csv), and "sources/c.zip" (application/zip) that is not a zip file
  and a stub call that records its calls and returns {"facts": [{"kind": "entity", "entity_type": "action_item",
    "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "x", "quote": "not there", "confidence": 0.9}]}
  and an empty temporary directory r, which has no gen subdirectory
When build_conversations(sources, model="m", call=stub, repo_root=r) is called
Then it returns a ConvBuild with facts 1, because its dependencies were loaded from the tool root
  (the parent of the gen directory holding conversation_pipeline.py)
```
