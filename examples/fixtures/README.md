# Fixtures

## llm-cache/

A recorded extraction of the three conversation samples in
`examples/conversations/` (`enron-brazil.mbox`, `ami-ES2002d.vtt`,
`pythondev-help.zip`), made with `claude-sonnet-5-5`
(default config: `chunk_chars = 6000`, `overlap_chars = 400`, `passes = 2`).

It holds 60 cached model replies: 56 extraction calls (pass 1 at the top
level, pass 2 under `pass-2/`) and 4 supersedes-link calls. Each file is
`{"model": ..., "response": ...}`; the responses are extracted facts and
link pairs only.

Copying it to `<workspace>/.factpull/llm/` before the first build makes
extraction replay the same facts, so checks that depend on particular facts
(for example the Central Maine Power amount, the "misallocated to Jeff Ader"
risk and the reallocation action item) do not depend on what a fresh
extraction happens to find:

```
tools/samples/seed_fixture.sh <workspace>
```

Calls the recording does not contain still run live: claim alignment,
contradiction finding, party merging and cross-source checks.

The cache is keyed on the request, so it goes stale (extraction calls run
live again) if the conversation samples, the chunker or the extraction
prompts or schema change.

## claim-joins.json

123 pairs of observations from three saved `factpull eval` runs of the
cases in `examples/eval/` (conversations and documents) that D9's claim
matching joined, each checked by hand: `correct` is true when both
observations state the same claim. They are every join at score 2 and
4, and 30 of each case's joins at score 3. `sources` maps each
`run_id` to its source. claim-identity's AC-CID-002 checks the matching
rules against them, so a later change to the rules is measured against
the same pairs.
