# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `claim_matcher.py`.

```
canonicalize(ledger, current: dict[str, str], *, model: str | None, call=None, cache_dir: str | None = None,
             vetoes: list | None = None, repo_root: str = ".") -> Ledger
value_kind(value, persons: set[str]) -> str
VETO_RULES = ("cooccur", "kind", "quote")
KIND_SHARE = 0.8
find_contradictions(ledger, current: dict[str, str], *, model: str | None, call=None,
                    cache_dir: str | None = None, repo_root: str = ".") -> list[list[str]]
judge_values(ledger, current: dict[str, str], *, model: str | None, call=None,
             cache_dir: str | None = None, repo_root: str = ".") -> dict[str, dict]
same_span(a: dict, b: dict) -> bool
ALIGN_PROMPT: str
ALIGN_SCHEMA: dict
BATCH = 300
MIN_CONFIDENCE = 0.7
CONTRA_PROMPT: str
CONTRA_SCHEMA: dict
CONTRA_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
JUDGE_PROMPT: str
JUDGE_SCHEMA: dict
VERDICTS = ("same", "different", "conflict")
```

`ledger` and the result are `fact-ledger` `Ledger`s; `claim_key` and
`normalize` are `fact-ledger`'s. When `call` is `None`, `llm-client`'s
`call` is used. Both are reached through dependency loading with
`repo_root` (from `<repo_root>/gen/<slug>/` when it exists, else from
the tool root, the parent of the `gen` directory holding
`claim_matcher.py`). `canonical` is `discrepancy-detector`'s, reached
the same way. An observation's `fact` is in the `fp-records`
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
member that comes first in candidate order is the group's *head* and
gives its claim key. The other members are then taken in candidate
order: each joins the group unless a veto (below) holds between it and
the head or a member that already joined, in which case it stays its own
claim and, when `vetoes` is a list, one dict is appended to it:
`{"rule", "claim_key", "other_claim_key", "confidence"}`, with `rule`
the first of `VETO_RULES` that holds (against the earliest such member
in candidate order), `claim_key` that member's key, `other_claim_key`
the vetoed member's key, and `confidence` the group's. Every observation
whose canonical claim key is a joined member's gets the group's claim key
instead. `LlmError` is not caught.

### Vetoes

The model can take two properties named differently for one; the data
can show they are not. A veto applies only to two candidates whose
*slots* (`normalize` of their facts' `attribute`) differ. Each candidate
is read through its first observation, as in its line. The *facts seen*
are the `attribute`-kind observations whose content hash equals
`current[source]`, with their canonical subject entity keys from Step 1.

- `cooccur`: some run has, for one subject entity key whose
  `normalize(entity_type)` is that of either candidate, observations
  among the facts seen with both slots. One reading gave both, so they
  are different properties.
- `kind`: both slots have a *kind* and the kinds differ. The kind of a
  slot of an entity type is the `value_kind` that at least `KIND_SHARE`
  of the non-`None` values of the facts seen with that
  `normalize(entity_type)` and slot have; when none has that share, or
  there is no value, the slot has no kind, and vetoes nothing.
  `value_kind(value, persons)`: `boolean` for a `bool` or a text that
  is `true` or `false` after `normalize`; else, with `t` the
  `normalize(str(value))`: `date` when `canonical(t)` matches
  `^\d{4}-\d{2}(-\d{2})?$`; `number` when `t` with `,` removed matches
  `^[-+]?[$€£]?\d+(\.\d+)?( ?[a-z%]{1,12})?$`; `person` when `t` is in
  `persons`; else `text`. `persons` holds `normalize(entity_name)` of
  every ledger observation whose `normalize(entity_type)` is `person`,
  and `normalize(target_name)` of every relationship whose
  `normalize(target_type)` is `person`.
- `quote`: the two evidence quotes are equal after `normalize`, and the
  two values share no word (runs of `[a-z0-9]` in
  `normalize(str(value))`). One sentence gave two different facts.

So "deadline 1 April" in one mail and "due_date 3 April" in another can
still join: neither reading has both, both are dates, and the quotes
differ.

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

## Contradictions

`find_contradictions` takes a ledger whose observations already carry
canonical claim keys (the result of `canonicalize`) and returns pairs of
claim keys that cannot both hold. It returns `[]` when `model` is
`None`. The candidates are the distinct `claim_key`s of observations
whose content hash equals `current[source]` and whose fact is an
`attribute`, or an `entity` whose `entity_type` is in `CONTRA_TYPES`, in
order of first such observation; with fewer than two it returns `[]`
without a call. Otherwise they are sent in batches of at most `BATCH`,
in order, each as one call `call(CONTRA_PROMPT, <lines>,
CONTRA_SCHEMA, model=model, cache_dir=cache_dir)`. `<lines>` holds, for
the `n`-th candidate of the batch (from 1) and that key's first such
observation, `<n>. <entity_type> "<entity_name>"`, followed for an
attribute by `: <attribute> = <value>` (as in Step 2), then
` | "<quote>" | <source>`, joined by `\n`.

A returned pair `{"a", "b", "confidence"}` is kept when `confidence >=
MIN_CONFIDENCE`, `a` and `b` differ and lie between 1 and the batch
size, and the two candidates' first observations have different
sources. Kept pairs give `[<a's claim key>, <b's claim key>]`, in the
order returned, batch by batch, without a pair already given in either
order. `LlmError` is not caught.

`CONTRA_SCHEMA` is exactly:

```json
{"type": "object", "additionalProperties": false, "required": ["pairs"],
 "properties": {"pairs": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["a", "b", "confidence"],
   "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}, "confidence": {"type": "number"}}}}}}
```

`CONTRA_PROMPT` is exactly the text of this block:

```text
Each numbered line is a claim taken from a conversation: a decision, action item, commitment, risk, answer or property value, with the words it comes from and its source. Find pairs of lines from different sources that cannot both be true now, because one reverses, corrects or replaces what the other says about the same thing, for example a different owner, amount, date or outcome. Ignore pairs that only add detail or that concern different things. Return each pair as its two line numbers with your confidence from 0 to 1.
```

## Value judgments

`judge_values` takes a ledger whose observations already carry canonical
claim keys (the result of `canonicalize`) and asks the model, for each
attribute claim whose sources give different values, whether those
values really disagree. It returns `{}` when `model` is `None`. The
candidates are the distinct `claim_key`s of `attribute`-kind
observations whose content hash equals `current[source]` that have at
least two distinct values among those observations, a value compared as
`normalize(str(value))` (booleans as `true`/`false`), in order of first
such observation; with none it returns `{}` without a call. They are
sent in batches of at most `BATCH`, in order, each as one call
`call(JUDGE_PROMPT, <lines>, JUDGE_SCHEMA, model=model,
cache_dir=cache_dir)`. `<lines>` holds, for the `n`-th candidate of the
batch (from 1), `<n>. <entity_type> "<entity_name>": <attribute> |`
from its first such observation, followed by, for each distinct value
in order of first observation, ` "<value>" ("<quote>", <source>);`
with the value as written by that first observation (`str`, booleans
as `true`/`false`) and that observation's quote and source; the lines
are joined by `\n`.

A reply without a `judgments` list counts as an empty list. A judgment
`{"n", "verdict", "value", "confidence"}` is used when `n` lies between
1 and the batch size, `verdict` is in `VERDICTS`, `confidence >=
MIN_CONFIDENCE`, and no earlier judgment of the batch named the same
`n`. The result maps the `n`-th candidate's claim key to
`{"verdict": <verdict>, "value": <value>}`, where `value` is the
judgment's `value` for `same` (`None` when it is empty) and `None`
otherwise. `LlmError` is not caught.

`JUDGE_SCHEMA` is exactly:

```json
{"type": "object", "additionalProperties": false, "required": ["judgments"],
 "properties": {"judgments": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["n", "verdict", "value", "confidence"],
   "properties": {"n": {"type": "integer"}, "verdict": {"enum": ["same", "different", "conflict"]},
                  "value": {"type": "string"}, "confidence": {"type": "number"}}}}}}
```

`JUDGE_PROMPT` is exactly the text of this block:

```text
Each numbered line is one property of one thing, followed by the different values that sources gave for it, each with the words it comes from and its source. Judge each line's values. Answer "same" when they say the same thing in different words, for example "mostly plastic" and "plastic", or "$5 MM" and "5 million dollars", and give the one value to keep. Answer "different" when they are not values of one property at all, so they should not be compared, for example a count of colours and a colour, or the height of one part and the thickness of another. Answer "conflict" when they disagree about the same property. Return one judgment per line: its number, the verdict, the value to keep for "same" (otherwise an empty string), and your confidence from 0 to 1.
```
