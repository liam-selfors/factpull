# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `conv_modeler.py`.

```
model_conversations(conversations: list, facts: list[tuple[Fact, str | None]], *,
                    reserved: list[str] = (), current: list | None = None,
                    repo_root: str = ".") -> tuple[LogicalModel, list[RowBatch]]
table_name(text: str) -> str
FIXED = ("conversation", "participant", "conversation_participant", "message", "fact", "entity", "entity_link")
```

`conversations` are `conv-records` `Conversation` objects, read through
their attributes only (`conversation_id`, `source_id`, `medium`, `title`,
`started_at`, `participants`, `messages`; a participant's
`participant_id`, `display_name`, `email`, `handle`; a message's
`message_id`, `sender`, `sent_at`, `start_seconds`, `end_seconds`,
`reply_to`, `location`, `text`). Each fact comes with the `message_id` its
quote lies in, or `None`. `Fact`, `LogicalModel`, `EntityType`, `Field`,
`Relationship` and `fact_id` are `fp-records`'; `RowBatch` and
`ProvenanceRow` are `record-loader`'s; `canonical` is
`discrepancy-detector`'s and `normalize` is `fact-ledger`'s. All are reached through
dependency loading with `repo_root` (from `<repo_root>/gen/<slug>/` when
it exists, else from the tool root, the parent of the `gen` directory
holding `conv_modeler.py`).

## `table_name`

Lowercase the text, replace each run of characters other than `a`–`z`
and `0`–`9` with `_`, strip `_` from both ends, prefix `t_` when the
result starts with a digit, and use `unnamed` when it is empty.

## Fixed tables

Entity types, in this order, each with `description` `None`,
`source_ids` the sorted distinct source ids of the conversations, and
fields `nullable` false unless marked `null`:

1. `conversation`: `conversation_id string` (key), `source_id string`,
   `medium string` (`accepted_values` `["email", "chat", "meeting", "document"]`),
   `title string` null, `started_at timestamp_tz` null.
2. `participant`: `participant_id string` (key), `display_name string`,
   `email string` null, `handle string` null.
3. `conversation_participant`: `conversation_id string`,
   `participant_id string` (key: both).
4. `message`: `message_id string` (key), `conversation_id string`,
   `sender string`, `sent_at timestamp_tz` null, `start_seconds
   decimal(12,3)` null, `end_seconds decimal(12,3)` null, `reply_to
   string` null, `location string` null, `text string`.
5. `fact`: `fact_id string` (key), `kind string`, `entity_type string`,
   `entity_name string`, `attribute string` null, `value string` null,
   `value_type string` null, `relation string` null, `target_type
   string` null, `target_name string` null, `source_id string`,
   `message_id string` null, `quote string`, `confidence decimal(4,3)`.
6. `entity`: `entity_key bigint` (key), `entity_type string`, `name
   string`, `participant_id string` null.
7. `entity_link`: `from_entity_key bigint`, `relation string`,
   `to_entity_key bigint` (key: all three).

Relationships, in this order (`nullable` true only where the from field
is null): `conversation_participant_conversation_id` and
`conversation_participant_participant_id`, `message_conversation_id`,
`message_sender` (to `participant.participant_id`), `fact_message_id`,
`entity_participant_id`, `entity_link_from_entity_key` and
`entity_link_to_entity_key` (to `entity.entity_key`). Each is named
`<from_entity>_<from_field>` and points at the key of the entity its
field names.

## Rows

All cells are text or `None`. Numbers are written with `str` (`1.5`,
`0.9`); booleans as `true`/`false`.

- `conversation`: one row per conversation, in order.
- `participant`: one row per distinct `participant_id`, in order of
  first appearance (conversation order, then participant order). Its
  `display_name` is the first one met that differs from the
  `participant_id` and from the `email`, else the first one met; `email`
  and `handle` are the first non-`None` ones met.
- `conversation_participant`: one row per (conversation, participant)
  pair, in that order, without repeats.
- `message`: one row per message, in conversation then message order.
  A message whose sender is not a participant of its conversation adds a
  participant row `(sender, sender, None, None)` (unless one exists) and
  a `conversation_participant` row for that pair, after the
  conversation's own pairs.
- `fact`: one row per fact in input order, skipping a fact whose
  `fact_id` was already written. `value` is the value written as text,
  `source_id`, `quote` and `confidence` come from its evidence.
- `entity`: an entity is an `(entity_type, name)` pair compared with
  `str.casefold` on the name. Going through the facts in order, each
  fact's own entity, then (for a relationship) its target, gets the next
  key (from 1) when first met; its row keeps the first spelling. An
  entity of type `person` whose name casefolds equal to the
  `display_name` of exactly one participant row gets that
  `participant_id`.
- `entity_link`: one row per relationship fact, without repeats.
- Typed tables: one entity type per distinct fact `entity_type`
  (including target types), in order of first entity key, named
  `table_name(entity_type)`, with `_2`, `_3`, … appended when that name
  is in `FIXED`, in `reserved`, or already taken. Fields: `entity_key
  bigint` not null (the primary key, and a relationship
  `<table>_entity_key` to `entity.entity_key`, not nullable, added after
  the fixed ones), `name string` not null, then one `string` nullable
  field per distinct attribute of that type's facts,
  in order of first appearance, named `table_name(attribute)` (with `_2`,
  … when it would repeat a field name). One row per entity of that type,
  in key order; an attribute cell holds a value chosen as "Cells"
  states.

## Cells

A cell's facts are the facts of its row's entity with its attribute. A
fact's said time is its message's `sent_at`, else that message's
conversation's `started_at`, else none. The fact *said last* among
some facts is the one with the latest said time (facts with one come
after those without), then the largest evidence location `start`
(`None` counting as `-1`), then the one later in `facts`. Its *own
value* is `str(value)` (booleans as `true`/`false`).

- Without `current` (`None`), a cell holds the own value of its facts'
  fact said last, and its provenance comes from that fact.
- With `current`, a list parallel to `facts` holding, per fact, `None`
  or `[claim_key, current_value, resolution]` or `[claim_key,
  current_value, resolution, correction]` (as `conversation-pipeline`
  gives it from `ledger-pipeline`; a missing `correction` counts as
  `None`). A `correction` that is not `None` is `{"correction_id",
  "actor", "at", "value"}`: a person corrected what the fact states, and
  the fact's own value is then that `value` (`str`, `None` as `None`).
  The cell's *claim* is the entry of
  its facts' fact said last. So a cell follows its claim, whatever
  names or spellings the claim joins.
  - When that entry is `None`, or its `current_value` is `None`, the
    cell is `None`, and it has a provenance row with `source_id` `""`,
    `location` `""`, `confidence` `0.0` and `quote` `no current value
    for claim <claim_key>` (`no claim` when the entry is `None`). An
    older value is never shown instead.
  - When `resolution` is not `None` (a person resolved it to this
    value), the cell holds `current_value` as given, and its provenance
    row has `source_id` `factpull resolve`, `location` the resolution's
    `at`, `quote` `<actor>: <note>` (`<actor>` alone when the note is
    `None`) and `confidence` `1.0`, even when no fact states the value.
  - Otherwise, among all the facts (not only the cell's) whose entry
    names the same claim, the fact said last whose value, as the detector writes one
    (`canonical(normalize(<own value>))`), equals
    `canonical(normalize(current_value))` gives the cell its own value
    (so its wording is kept) and its provenance. When there is none, the
    cell holds `current_value`, with the provenance of the cell's facts'
    fact said last. When the fact that gives the provenance has a
    `correction`, its row's `location` is followed by `; corrected
    <correction_id> by <actor> at <at>`, and its `quote` stays the
    source's (so the row shows what the source stated and who corrected
    it); when that `correction` has `"added": True` (a person added the
    fact, which no extraction found), by `; entered by <actor> at <at>
    (<correction_id>)` instead. In this choice a fact with an added
    correction counts as said before every fact without one, so when an
    extraction later finds the same value the cell shows one value, with
    the extracted fact's provenance.

All typed table fields are `string`, so every value fits its column.

## Provenance

One `ProvenanceRow` per non-`None` attribute cell, per `None` cell that
"Cells" gives a row, and per `name` cell of a typed table: `entity` the
table, `entity_key` the key as text, `field` the field; unless "Cells"
states them, `source_id`, `quote` and `confidence` from the evidence of
the fact that gave the value (for `name`, the entity's first fact), and
`location` the message's `location` when the fact's message is known,
else `chars <start>-<end>`.

The batches are returned in entity type order, each with the entity's
field names as `columns` and types as `types`.
