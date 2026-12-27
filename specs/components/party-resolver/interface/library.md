# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `party_resolver.py`.

```
resolve_parties(participants: list[dict], entities: list[dict], tables: list[dict], *, model: str | None = None,
                call=None, cache_dir: str | None = None, reserved: list[str] = (), repo_root: str = ".") -> PartyBuild
person_key(name: str | None) -> str
org_key(name: str | None) -> str
column_roles(columns: list[str], rows: list[list[str | None]]) -> dict
MERGE_PROMPT: str
MERGE_SCHEMA: dict
FIXED = ("party", "party_member")
BATCH = 300
MIN_CONFIDENCE = 0.8
```

`PartyBuild` is a dataclass (`eq=True`) with the fields of
`interface/data/PartyBuild.md`, in that order. `LogicalModel`,
`EntityType`, `Field` and `Relationship` are `fp-records`'; `RowBatch`
is `record-loader`'s; when `call` is `None`, `llm-client`'s `call` is
used. All are reached through dependency loading with `repo_root` (from
`<repo_root>/gen/<slug>/` when it exists, else from the tool root, the
parent of the `gen` directory holding `party_resolver.py`).

Inputs:

- `participants`: dicts `{"participant_id", "display_name", "email",
  "handle"}` (the `conv-modeler` participant rows).
- `entities`: dicts `{"entity_key", "entity_type", "name",
  "participant_id"}` (the `conv-modeler` entity rows; `entity_key` is
  text).
- `tables`: dicts `{"source_id", "entity", "columns", "rows"}`, one per
  table read by the build, `entity` the table's entity name and `rows`
  lists of cells (text or `None`).

## Keys

`person_key(name)`: `None` gives `""`. Casefold; when the text holds
exactly one `,`, the part after it, a space, and the part before it
("Last, First" becomes "First Last"); replace each character other than
a letter, digit, space, `-` or `'` with a space; split on whitespace;
drop tokens of one character and the tokens `jr`, `sr`, `ii`, `iii`;
join with one space.

`org_key(name)`: `None` gives `""`. Casefold; replace each character
other than a letter or digit with a space; split; drop a leading `the`
and then, repeatedly, a last token in `inc`, `incorporated`, `corp`,
`corporation`, `co`, `company`, `llc`, `ltd`, `limited`, `plc`, `gmbh`,
`sa`, `ag`; join with one space.

## Table columns

`column_roles(columns, rows)` returns `{"email": i | None, "name": i |
None, "first": i | None, "last": i | None, "org": i | None, "people":
[i, ...]}`, column
indexes chosen from column names normalized as: lowercase, each run of
characters other than `a`–`z` and `0`–`9` replaced by `_`, `_` stripped
from both ends. Each role takes the first column that fits:

- `email`: the name contains `email`, and every non-empty cell of the
  column contains `@`.
- `name`: the name is `name`, `full_name`, `person`, `person_name`,
  `contact`, `contact_name` or `employee`.
- `first` and `last`: names `first_name` and `last_name` (both must
  exist, else both are `None`).
- `org`: the name is `company`, `company_name`, `organization`,
  `organisation`, `org`, `employer`, `account`, `account_name`,
  `counterparty` or `vendor`.
- `people`, a list of every column, in order, that names a person
  related to the row without being the row itself: the name is
  `originator`, `owner`, `manager`, `assignee`, `assigned_to`, `rep`,
  `sales_rep`, `account_manager`, `author`, `approver`, `reviewer`,
  `lead` or `sponsor`, or ends in `_by` (such as `approved_by`), and the
  column is none of the other roles.

## Members

Members, in this order, each with `kind` (`person` or `organization`),
`member_kind`, `member_ref`, `source_id`, `name` and `email`:

1. Each participant whose `participant_id` starts with neither
   `document:` nor `audio:` (a document's or a recording's own
   participant is not a person):
   `person`, `participant`, its `participant_id`, `None`, its
   `display_name`, its `email`.
2. Each entity whose `entity_type` casefolded is `person`: `person`,
   `entity`, its `entity_key`, `None`, its `name`, `None`; whose
   `entity_type` casefolded is `organization`, `organisation` or
   `company`: `organization`, likewise. Other entities are not members.
3. For each table, in order, and each row, in order (`n` from 1): when
   the row has a non-empty `email` cell, a non-empty `name` cell, or
   non-empty `first` and `last` cells, a `person` member `table_row`
   with `member_ref` `<entity>:<n>`, its `source_id`, `name` the `name`
   cell (else `first + " " + last`, else `None`) and `email` the `email`
   cell; then, when the row has a non-empty `org` cell, an
   `organization` member `table_row` with `member_ref`
   `<entity>:<n>:org`, `name` that cell and `email` `None`; then, for
   each `people` column with a non-empty cell, a `person` member
   `table_row` with `member_ref` `<entity>:<n>:<column name>`, `name`
   the cell and `email` `None`, or, when the cell contains `@`, `name`
   `None` and `email` the cell.

## Linking

Members are joined into parties (transitively), only within one `kind`:

- `person` members whose emails are equal after casefolding;
- `person` members whose `person_key(name)` is equal and has at least
  two tokens (a participant whose `display_name` equals its `email`
  is linked by email only);
- an entity member and the participant its `participant_id` names;
- `organization` members whose `org_key(name)` is equal and not empty.

A member that links to nothing is a party of its own.

Then, only when `model` is not `None` and there are at least two
parties: the parties, in order of first member, are sent in batches of
at most `BATCH`; each batch is one call `call(MERGE_PROMPT, <lines>,
MERGE_SCHEMA, model=model, cache_dir=cache_dir)` with, for the `n`-th
party of the batch (from 1), the line `<n>. <kind>: <name> | names:
<distinct member names, in member order, joined by "; "> | emails:
<distinct member emails, in member order, joined by "; ">`, lines joined
by `\n`. A returned group is used when its `confidence >=
MIN_CONFIDENCE`; its members are its distinct numbers between 1 and the
batch size, in the order given, of parties of the same `kind` as its
first valid number, without numbers used by an earlier group of the
batch; with at least two members, those parties become one. `LlmError`
is not caught.

## Parties

Parties are in order of first member. A party's `name` is the member
name, among non-`None` names, that occurs most often, ties going to the
one with the most whitespace-separated tokens and then to the first;
with no names, its first email. Its `email` is the first non-`None`
member email. Its `party_id` is `p` followed by the first 12 hex
characters of the SHA-256 of `kind + "|" + k`, where `k` is the
smallest of its members' keys (`person_key(name)` for a person, else
`org_key(name)`; members without a name use their casefolded email;
empty keys are ignored; with none, its first member's `member_ref`).
Parties kept apart can share that id (two people called `Omar`, or one
name with two emails). Then each of them, and only they, gets instead
`p` followed by the first 12 hex characters of the SHA-256 of `kind +
"|" + k + "|" + d`, where `d` is the smallest casefolded email among its
members when one has an email, else its smallest `member_ref`. So every
party of a build has its own id, an id that didn't collide is unchanged,
and a colliding party's id does not depend on the order of parties:
only, without an email, on which rows or messages it holds.

`parties` holds one dict per party `{"party_id", "kind", "name",
"email", "members"}`, `members` its member dicts (with the keys above)
in member order.

## Tables

Names: each of `FIXED`, with `_2`, `_3`, … appended when in `reserved`
or already used. Entity types, `description` `None`, `source_ids` the
sorted distinct non-`None` member `source_id`s, fields not nullable
unless marked `null`:

1. `party`: `party_id string` (key), `kind string` (`accepted_values`
   `["person", "organization"]`), `name string`, `email string` null,
   `members bigint`.
2. `party_member`: `member_kind string`, `member_ref string` (key: both),
   `party_id string`, `source_id string` null, `name string` null,
   `email string` null.

One relationship, `party_member_party_id` (to `party.party_id`, not
nullable). Rows: one per party, `members` its member count as text; one
per member, in party then member order. Each batch has the field names
as `columns`, their types as `types`, and no provenance rows.

`MERGE_SCHEMA` is exactly:

```json
{"type": "object", "additionalProperties": false, "required": ["groups"],
 "properties": {"groups": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["members", "confidence"],
   "properties": {"members": {"type": "array", "items": {"type": "integer"}},
                  "confidence": {"type": "number"}}}}}}
```

`MERGE_PROMPT` is exactly the text of this block:

```text
Each numbered line is a person or an organization seen in a company's emails, chats, meetings or tables, with the names and email addresses it was seen under. Group the lines that are the same real-world person, or the same real-world organization: for example a nickname, a shortened name or a name with a title. Never group a person with an organization. Leave a line out unless you are sure. Return each group as its line numbers with your confidence from 0 to 1.
```
