# AC-BUILD-026

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w with [model] provider "none", a fake dmt that logs its first argument, a source
  standup.vtt ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"), and <w>/.factpull/ledger/claims.jsonl
  holding the two lines "{not json\n" and
  '{"claim_id": "x", "claim_key": "k", "matched": null, "observation_id": "zz", "rule": "new"}\n'
When main(["build", "--workspace", w]) is called
Then it returns 3, stderr starts with "factpull: cannot read " and contains "claims.jsonl line 1: not a claim record",
  the fake dmt was never run, and claims.jsonl's bytes are unchanged
```
