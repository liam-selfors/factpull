# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `cross_checker.py`.

```
find_cross_source(claims: list, tables: list[dict], parties: list[dict], *, model: str | None, call=None,
                  cache_dir: str | None = None, quotes: dict | None = None, repo_root: str = ".") -> list[dict]
label_columns(rows: list[list[str | None]], width: int) -> list[int]
CHECK_PROMPT: str
CHECK_SCHEMA: dict
CHECK_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
BATCH = 100
MAX_ROWS = 5
MIN_CONFIDENCE = 0.7
```

When `call` is `None`, `llm-client`'s `call` is used, reached through
dependency loading with `repo_root` (from `<repo_root>/gen/llm-client/`
when it exists, else from the tool root, the parent of the `gen`
directory holding `cross_checker.py`). `claims` are
`discrepancy-detector` `Claim`s, read through their attributes
`claim_key`, `kind`, `entity_type`, `entity_name`, `subject` and
`current_value`. `tables` are dicts `{"source_id", "entity", "columns",
"rows"}`. `parties` are `party-resolver` party dicts (`kind`, `members`,
each member with `member_kind`, `member_ref`, `name`). Text is compared
after `norm(t)`: casefold, each run of whitespace replaced by one space,
stripped.

## Candidates

`label_columns(rows, width)` returns, in order, the indexes `i <
width` of columns whose non-empty cells all contain a letter, are
pairwise different after `norm`, and number at least one.

A claim is checked when its `kind` is `attribute`, or `entity` with an
`entity_type` in `CHECK_TYPES` or equal to `person` or `organization`.
Its rows, in table then row order, without repeats, at most `MAX_ROWS`:

- by label: a row with a cell in one of its table's label columns whose
  `norm` text has at least 6 characters and occurs in
  `norm(entity_name)` bounded by the start, the end or a character that
  is not a letter or digit on each side;
- by party: when `entity_type` is `person` or `organization`, row `n`
  of table `entity` when a `table_row` member whose `member_ref` is
  `<entity>:<n>`, or `<entity>:<n>:` followed by anything, belongs to a
  party of that kind with a member whose `norm(name)` equals
  `norm(entity_name)`.

Each (claim, row) is a candidate, in claim order and then row order.

## The check

With no candidates, or when `model` is `None`, the result is `[]` and
no call is made. Otherwise candidates are sent in batches of at most
`BATCH`, each as one call `call(CHECK_PROMPT, <lines>, CHECK_SCHEMA,
model=model, cache_dir=cache_dir)`, where the `n`-th candidate (from 1)
gives the line

`<n>. Claim: <entity_type> "<entity_name>"[: <subject> = <current_value>][ (said: "<quote>")] | Row <row> of <entity> (<source_id>): <column>=<cell>; ...`

with the first bracketed part only for an attribute, the second only
when `quotes` (a dict from claim key to the words the claim was taken
from) has the claim's key, and the row's non-empty
cells in column order, joined by `; `; lines joined by `\n`.

A returned check `{"n", "verdict", "column", "confidence"}` gives a
finding when `verdict` is `disagrees`, `confidence >= MIN_CONFIDENCE`,
`n` is between 1 and the batch size, and `column` is a column of that
row's table whose cell is not empty. The finding is `{"claim_key",
"source_id", "entity", "row", "column", "value", "confidence"}`, `row`
the 1-based row number and `value` the cell. Findings come in the
order returned, batch by batch, keeping only the first for each
(`claim_key`, `source_id`, `entity`, `row`). `LlmError` is not caught.

`CHECK_SCHEMA` is exactly:

```json
{"type": "object", "additionalProperties": false, "required": ["checks"],
 "properties": {"checks": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["n", "verdict", "column", "confidence"],
   "properties": {"n": {"type": "integer"}, "verdict": {"type": "string", "enum": ["agrees", "disagrees", "unrelated"]},
                  "column": {"type": "string"}, "confidence": {"type": "number"}}}}}}
```

`CHECK_PROMPT` is exactly the text of this block:

```text
Each numbered line pairs a claim taken from a company's conversations with a row from one of its tables. For each line decide whether the row is about the same thing as the claim and, if so, whether it agrees or disagrees with the claim, allowing for different wording, units and formats. Use the quoted words as well as the claim: a claim that says the row's value is wrong, was a mistake or must change disagrees with the row, even when its words repeat that value (for example "it was incorrectly allocated to X" disagrees with a row that says X). Answer "unrelated" when the row is about something else or has nothing to say about the claim. For "agrees" and "disagrees", name the column that decides it. Return every line number with your verdict, the column (empty for "unrelated") and your confidence from 0 to 1.
```
