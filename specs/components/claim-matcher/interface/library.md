# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `claim_matcher.py`.

```
canonicalize(ledger, current: dict[str, str], *, model: str | None, call=None, cache_dir: str | None = None,
             repo_root: str = ".") -> Ledger
same_span(a: dict, b: dict) -> bool
ALIGN_PROMPT: str
ALIGN_SCHEMA: dict
BATCH = 300
MIN_CONFIDENCE = 0.7
```

`ledger` and the result are `fact-ledger` `Ledger`s; `claim_key` and
`normalize` are `fact-ledger`'s. When `call` is `None`, `llm-client`'s
`call` is used. Both are reached through dependency loading with
`repo_root` (from `<repo_root>/gen/<slug>/` when it exists, else from
the tool root, the parent of the `gen` directory holding
`claim_matcher.py`). An observation's `fact` is in the `fp-records`
`to_dict` form; its `evidence` is `{"source_id", "location", "quote",
"confidence"}` and `location` holds at least `start` and `end`. An
observation's source is its run's `source_id` and its content hash its
run's `content_hash`. `current` maps each source id now in the workspace
to its content hash.

## Result

The result has the same `runs` and `events` lists and, in the same
order, one new dict per observation (the input dicts are not changed)
holding every key of the input observation plus:

- `raw_claim_key`: the input `claim_key`;
- `entity_key`: the canonical key of its subject entity;
- `target_key`: for a relationship, the canonical key of its target
  entity, else `None`;
- `claim_key`: its canonical claim key.

An entity is named by its entity key, `claim_key({"kind": "entity",
"entity_type": t, "entity_name": n})`. An observation's subject entity
is `(entity_type, entity_name)` of its fact; a relationship's target is
`(target_type, target_name)`.

## Step 1: entity aliases from shared evidence

`same_span(a, b)` takes two evidence dicts and is true when their
`location` ranges overlap by at least half the shorter one:
`2 * (min(a.end, b.end) - max(a.start, b.start)) >= min(a.end - a.start,
b.end - b.start)` and the overlap `min(a.end, b.end) - max(a.start,
b.start)` is greater than 0.

Two `entity`-kind observations are linked when they have the same
`entity_type`, different entity keys, different runs, the same source
and content hash, and `same_span` of their evidence. Linked entity keys
form groups (linking is transitive). Each group's canonical key is the
member with the most `entity`-kind observations in the ledger, ties
going to the member observed first; every other member is an alias of
it. An entity key in no group is its own canonical key.

The canonical claim key of an observation is `claim_key` of its fact
with `entity_name` replaced by the canonical entity's name and, for a
relationship, `target_name` by the canonical target's name, where an
entity's name is its key without the leading `entity|<type>|`.
`entity_key` and `target_key` are the canonical keys.

## Step 2: matched attribute claims

Only when `model` is not `None`. The candidates are the distinct
canonical claim keys of `attribute`-kind observations whose content hash
equals `current[source]`, in order of first such observation. With fewer
than two, nothing more is done. Otherwise they are sent in batches of at
most `BATCH`, in order; each batch is one call
`call(ALIGN_PROMPT, <lines>, ALIGN_SCHEMA, model=model,
cache_dir=cache_dir)`, where `<lines>` holds, for the `n`-th candidate
of the batch (from 1) and that key's first such observation, the line
`<n>. <entity_type> "<entity_name>": <attribute> = <value> | "<quote>" | <source>`
(the value written with `str`, booleans as `true`/`false`), joined by
`\n`.

A returned group is used when its `confidence >= MIN_CONFIDENCE`. Its
members are its distinct numbers between 1 and the batch size, in the
order given, without numbers already used by an earlier group of the
same batch; a group left with fewer than two members is dropped. The
member that comes first in candidate order gives the group's claim key;
every observation whose canonical claim key is another member's gets
that claim key instead. `LlmError` is not caught.

`ALIGN_SCHEMA` is exactly:

```json
{"type": "object", "additionalProperties": false, "required": ["groups"],
 "properties": {"groups": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["members", "confidence"],
   "properties": {"members": {"type": "array", "items": {"type": "integer"}},
                  "confidence": {"type": "number"}}}}}}
```

`ALIGN_PROMPT` is exactly the text of this block:

```text
Each numbered line is a claimed value of a property of some thing, with the words it comes from and its source. The same thing may be named differently on different lines. Group the lines that state the same property of the same real-world thing, so that their values ought to agree: a later line may repeat, update or correct an earlier one. Put a line in at most one group and leave it out unless it clearly belongs with another line. Return each group as its line numbers with your confidence from 0 to 1.
```
