# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `corrections_task.py`.

```
main(argv: list[str], *, repo_root: str = ".", now: str | None = None) -> int
COLUMNS = ("statement", "claim", "entity_type", "entity", "attribute", "source", "sender", "sent_at", "quote",
           "stated_value", "same_sentence", "correction", "verb", "right_value", "note")
VERBS = ("source_wrong", "misread", "not_a_fact")
```

`fp-config` (`find_workspace`, `ConfigError`), `correction-ledger`
(`read`, `in_force`, `CorrectionError`), `discrepancy-task`
(`statements`, `statement_id`, `same_value`, `record`, `default_actor`,
`TaskError`) and `tabular-reader` (`read_table`, `TableReadError`) are
reached through dependency loading with `repo_root`, which is passed on,
and called as attributes of the loaded module, so a test can replace one.
The ledger directory is `<workspace>/.factpull/ledger`. `now` is the
current UTC time written `YYYY-MM-DDTHH:MM:SSZ`; when `None`, it is taken
from the clock.

## Arguments

- `["corrections", "export"]` followed, in any order, by `--claim ID`,
  `--source SOURCE`, `--file FILE` and `--workspace DIR`.
- `["corrections", "apply"]` followed, in any order, by `FILE` (the one
  argument that is neither an option nor an option's value) and
  optionally `--note NOTE`, `--actor ACTOR`, `--skip-stale` and
  `--workspace DIR`.

Arguments are checked before anything is read. Anything else (no or
another second word, an unknown option, an option missing its value or
given twice, a missing or second `FILE`) prints exactly
`factpull: usage: factpull corrections export [--claim ID] [--source SOURCE] [--file FILE] [--workspace DIR] | factpull corrections apply FILE [--note NOTE] [--actor ACTOR] [--skip-stale] [--workspace DIR]\n`
to stderr, prints nothing to stdout, and returns 3.

A `FILE` whose name does not end in `.csv`, compared casefolded, prints
`factpull: <FILE> is not a .csv file; save the sheet as CSV (UTF-8)` to
stderr and returns 3. A relative `FILE` is relative to the current
directory. Every other error prints one line `factpull: <message>` to
stderr, nothing to stdout, and returns the code given: a `TaskError` its
own `code`, a `ConfigError` 3, a `CorrectionError` or `TableReadError` 1,
and an `OSError` from reading or creating `FILE` `<FILE>: <its
strerror>`, 1.

## Export

The rows are the dicts of `statements(<DIR or the current directory>)`,
with `--source` only those whose target's `source_id` equals SOURCE, and
with `--claim` only those whose `claim` equals ID. With no row left it
prints `factpull: no statement to export` and returns 1, creating no file.
They are sorted by the target's `source_id`, then `message_id` (`None`
as `""`), then `entity_name` and `attribute`, both casefolded, and
otherwise keep their order, so readings of one message stand together.

A row's cells, by column: `statement`, `claim` and `entity_type` from the
dict; `entity`, `attribute`, `source`, `quote` and `stated_value` the
target's `entity_name`, `attribute`, `source_id`, `quote` and
`stated_value`; `sender` and `sent_at` the dict's; `same_sentence` the `statement`s,
in row order joined by `; `, of the other rows whose target has the same
`source_id` and `message_id` (and `quote`, when `message_id` is `None`)
and a `stated_value` that is `same_value`, but another name or attribute:
another reading of the same sentence, which one correction does not
cover (empty for most rows); `correction`, for each
correction in force (`in_force(read(ledger_dir))`) whose target's `kind`
is `statement` and whose `statement_id` is the row's, in order, `<verb>
<value, or - for None> by <actor> (<correction_id>)`, joined by `; `;
`verb`, `right_value` and `note` empty. A `None` cell is empty, and in
every cell a run of whitespace is one space.

A cell is *guarded*: when it starts with `=`, `+`, `-`, `@` and is not a
number (`^[-+]?[\d.,]*\d%?$`) or a lone `-`, a `'` is put in front, so that no
spreadsheet program runs text from a source as a formula.

The sheet is the header `COLUMNS` and the rows, written with `csv.writer`
(default dialect, so lines end `\r\n`). With `--file` it is written as
UTF-8 with a byte-order mark, which Excel needs to read accents, to a file
that must not exist yet: otherwise nothing is written, the error is
`<FILE> already exists; name another file`, code 1, since it may hold
someone's unapplied work. stdout is then `Wrote <n> statement(s) to
<FILE>. Fill in verb (source_wrong, misread or not_a_fact), right_value
and note, then run factpull corrections apply <FILE>.\n`. Without
`--file` the sheet itself is written to stdout, without a mark. Return 0.

## Reading a sheet

`read_table(FILE)` reads it: UTF-8, UTF-16 or cp1252, with `,`, `;` or
tab between cells, cells without surrounding whitespace and empty ones
`None`. Column names are compared casefolded; one of `statement`, `verb`,
`right_value` and `note` missing is the error `<FILE> has no column
<name>; export a sheet with factpull corrections export`, code 1. Only
those four are read. The others are there for the reader, so it does not
matter what a spreadsheet program made of a date, an id or a leading zero
in them, nor whether rows were sorted, filtered or removed.

A row is *filled in* when its `verb`, `right_value` or `note` is not
`None`. Other rows are left alone, and so are statements whose row was
removed: neither undoes a correction.

A filled-in row's *verb* is its `verb` casefolded, with each run of
spaces, `-` or `_` written `_` (`Source wrong` is `source_wrong`); its
*note* is its `note`, else NOTE; its *value* is its `right_value`,
without a leading `'` that guards one of `=`, `+`, `-`, `@`; a value
whose cell had that `'` is *guarded*.

## Checking

Every filled-in row is checked before anything is recorded. It has a
*problem*, the first of these that holds:

1. its `statement` is not `s:` and 16 lowercase hex characters:
   `no statement id; add a missing fact with factpull correct --missing`;
2. no verb: `say what is wrong in verb: source_wrong, misread or not_a_fact`;
3. a verb not in `VERBS`: `verb is <verb>; use source_wrong, misread or
   not_a_fact`, with `<verb>` as the cell has it;
4. no note: `no note; say why, or give --note for the whole sheet`;
5. `not_a_fact` with a value: `not_a_fact takes no right_value`; or
   another verb without one: `no right_value`;
6. a value a spreadsheet program changed: `right_value <value> looks
   changed by a spreadsheet program; format the column as text and type
   it again`, when it starts with `=` and is not guarded (a `'=...`
   typed on purpose is kept); is one of `#N/A`, `#REF!`,
   `#NAME?`, `#VALUE!`, `#DIV/0!`, `#NUM!`, `#NULL!`; or matches
   `^-?\d(\.\d+)?E[+-]\d+$` (`1.23E+15`);
7. a numeric date, which can be read two ways:
   `right_value <value> is a date that can be read two ways; write it as
   2026-01-05`, when it matches `^\d{1,2}[/-]\d{1,2}[/-]\d\d(\d\d)?$`
   or `^\d{1,2}\.\d{1,2}\.\d{4}$`;
8. an earlier filled-in row without a problem has the same `statement`
   and another verb or a value that is not `same_value`: `differs from
   line <that row's line>, about the same statement`.

A row that repeats an earlier one's `statement`, verb and value is left
out and counted nowhere; the earlier one's note is kept.

Then each row without a problem is *applied already* when a correction in
force by the actor (ACTOR, else `default_actor()`), of a statement target
with its `statement_id`, has its verb and a value that is `same_value`;
else *stale* when no dict of `statements(<workspace>)` has its
`statement`; else, for `source_wrong` and `misread`, it has the problem
`the source already states <value>` when its value is `same_value` as that
target's `stated_value`.

When a row has a problem, or one is stale and `--skip-stale` is not
given, nothing is recorded. stderr is `factpull: nothing recorded: <n>
row(s) of <FILE> need a look\n`, then for each such row (a stale one only
without `--skip-stale`) in file order
`  line <its line in the file>: <problem>\n`, a stale row's being
`<statement> is not in the last build; its source changed, or it was
corrected as not a fact`; and, when only stale rows stand in the way,
`  --skip-stale records the others\n`. It returns 1. `--skip-stale` never
skips a row with a problem.

## Recording

The rows left, in file order, are given to one `record(<ledger
directory>, items, actor=<the actor>, now=now)` call, each item `{"target",
"claim_key"}` from its statement's dict and `{"verb", "value", "note"}`
from the row (`value` `None` for `not_a_fact`). With none left it is not
called. stdout then has, per item, on one line, `<source_id> "<quote, a
run of whitespace written as one space>" now reads <value,
or "not a fact"> (<verb> <correction_id>)`, followed by `, replacing <the
replaced ids joined by ", ">` when there are any and by `; the decision
that the value is <the reopened values joined by ", "> no longer counts`
when there are any; then `Recorded <r> correction(s); <a> already
recorded, <s> stale skipped, <u> row(s) not filled in.`, `<r>` counting
the items whose result is not `already`, `<a>` the rows applied already
and the other items, and, when `<r>` is not 0, a last line `The next
build applies them.` Return 0.

## Test fixtures

A test makes a workspace with an empty `factpull.toml` and, instead of a
database, replaces `discrepancy-task`'s `statements` with a stub that
returns dicts in that component's form; `statement_id`, `same_value` and
`record` stay real. A target's `statement` is then
`discrepancy-task` `statement_id(<target>)`.
