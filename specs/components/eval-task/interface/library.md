# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `eval_task.py`.

```
main(argv: list[str], *, repo_root: str = ".", build=None, now=None) -> int
load_cases(path: str) -> dict
score_extraction(db_path: str, keys: list[dict], source_ids: list[str]) -> dict
score_disagreements(db_path: str, key: dict | None, case_id: str) -> dict
summarize(runs: list[dict], key: dict | None, case_id: str, *, digits: int | None = 4) -> dict
SCORED_KINDS = ("value_conflict", "superseded", "contradiction", "cross_source", "dropped")
```

`fp-config` (`load_config`, `default_config_text`) and `build-task`
(`main`) are reached through dependency loading with `repo_root`.
`build` is a callable taking a workspace path and returning an exit
code; when `None`, it calls `build-task` `main(["build", "--workspace",
workspace], repo_root=repo_root)` with `sys.stdout` and `sys.stderr`
both redirected to `<workspace>/build.log` (opened for writing, UTF-8),
and returns its result as an `int` (`None` counts as 0); an exception it
raises is written to that log with its traceback and counts as exit
code 1. `now` is a callable returning the current UTC time written
`YYYY-MM-DDTHH:MM:SSZ`; when `None`, the clock. Percentages are
fractions in `[0, 1]` everywhere except in `results.md`.

## Arguments

`argv` is `["eval"]` followed, in any order, by `--cases FILE` (default
`examples/eval/cases.json`), `--out DIR` (default `eval-results`),
`--runs N` (an integer from 1 to 20, default 3), `--case ID` and
`--cache DIR`. Relative paths are relative to the current directory.
Arguments are checked before anything else is read. An unknown option,
an option missing its value, an option given twice, any other
argument, or an `N` that is not such an integer, prints exactly
`factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] [--case ID] [--cache DIR]\n`
to stderr, prints nothing to stdout, and returns 3.

## Cases file

A JSON object:

```json
{"cases": [{"id": "conversations",
            "sources": ["../conversations/enron-brazil.mbox", "../tables/enron-originations.csv"],
            "extraction_keys": ["../conversations/answer-key.json"],
            "disagreement_key": "disagreement-key.json"}],
 "not_scored": [{"path": "../logs/deal-desk.log", "why": "No answer key: the log samples are synthetic."}]}
```

Every path is relative to the cases file's directory. `id` matches
`[a-z0-9-]+` and is unique; `sources` is a non-empty list;
`extraction_keys` is a list (it may be empty); `disagreement_key` may
be absent or `null`; `not_scored` may be absent. `load_cases(path)`
returns the object with every source and key path made absolute
(`os.path.normpath` of the join), `disagreement_key` defaulting to
`None` and `not_scored` defaulting to `[]`; `not_scored` entries are
kept as written.
It raises `ValueError` when the file cannot be read, is not JSON, or
breaks a rule above.

## Errors

Each prints one line `factpull: <message>\n` to stderr, nothing to
stdout, and returns 3, before any workspace is made:

- `load_cases` raises: `cannot read cases file <FILE>`;
- `--case ID` names no case: `no case <ID>`;
- a source or key file of a selected case does not exist: `<case id>:
  no file <its absolute path>` (the first missing one, in case order,
  then sources, extraction keys, disagreement key);
- `--cache DIR` is not a directory: `no cache directory <DIR>`.

## Answer keys

An extraction key is the format of `examples/conversations/answer-key.json`:

```json
{"about": "...",
 "expected": [{"id": "ami-battery", "source": "sources/ami-ES2002d.vtt", "types": ["decision"],
               "all": [["battery"]], "link": {"relation": "supersedes", "all": [["lcd"]]}}],
 "noise": [{"id": "passing-name", "types": ["person"], "any": [""], "no_participant": true, "single_word": true}],
 "complete": [{"source": "sources/ami-ES2002d.vtt", "types": ["decision"]}]}
```

`source`, `link`, `no_participant`, `single_word` and `complete` are
optional; `types` `["*"]` stands for every type. A `complete` scope
says the key lists every fact of those types in that source, so
precision can be measured there.

A disagreement key:

```json
{"about": "...",
 "expected": [{"id": "ami-case-sheet", "cases": ["conversations"], "kinds": ["cross_source"],
               "all": [["rubber"]], "sources": ["sources/ami-design-spec.csv"], "ids": []}],
 "false_alarms": [{"id": "battery-wording", "kinds": ["value_conflict"], "all": [["battery only"]]}]}
```

`sources` and `ids` are optional (default `[]`); a false alarm's
`cases` is optional, and without it the false alarm applies to every
case.

## Runs

For each selected case (only `--case ID` when given, else all, in file
order) and each `k` from 1 to `N`, the workspace is
`<out>/work/<case id>/run-<k>`, made absolute with
`os.path.abspath` before `build` gets it:

1. Remove it if it exists, then create it and `sources/` in it.
2. Write `factpull.toml` with `fp-config` `default_config_text()`.
3. Copy each source file to `sources/<its file name>`; its source id
   is `sources/<its file name>`.
4. With `--cache DIR`, copy the tree of `DIR` to `.factpull/llm`.
5. Print `<case id> run <k>/<N>: building` to stdout, call
   `build(workspace)`, and read `fp-config`
   `load_config(workspace).output.duckdb_path`.
6. The run is ok when the exit code is 0 and that file exists. Print
   `<case id> run <k>/<N>: ok`, or `<case id> run <k>/<N>: failed (exit
   <code>)`.

An ok run's record is `{"run": k, "ok": true, "extraction":
score_extraction(db, <the case's extraction keys, read as JSON, in
order>, <the case's source ids>), "disagreements":
score_disagreements(db, <the disagreement key, or None>, case id)}`; a
failed run's is `{"run": k, "ok": false, "exit_code": code}`. A
failed run does not stop the others.

## Extraction scoring

`score_extraction` opens `db_path` read-only and reads, from the
`main` schema, `entity` (`entity_key`, `entity_type`, `name`,
`participant_id`), `fact` (`entity_type`, `entity_name`, `kind`,
`attribute`, `value`, `source_id`) and `entity_link`
(`from_entity_key`, `relation`, `to_entity_key`); a missing table
counts as having no rows.

- An entity's text starts as its `name`. For each `fact` row in table
  order whose `entity_type` equals the entity's and whose
  `entity_name.casefold()` equals the entity's `name.casefold()`, the
  row's `source_id` joins the entity's sources, and for kind
  `attribute` ` | <attribute> <value>` is appended to its text (`None`
  written as `None`).
- Keyword groups match a text when every group has an alternative that
  occurs in `text.lower()`, compared with `alternative.lower()`.
- An item's types fit an entity when they are `["*"]` or hold its
  `entity_type`.
- An entity matches an expected item when the types fit, the item has
  no `source` or the entity has no sources or the `source` is among
  them, its text matches `all`, and, with `link`, it has an
  `entity_link` row from its key with `relation` equal to the link's
  whose target entity's text matches the link's `all`.
- The items are the expected items of every key in order whose `source`
  is absent or in `source_ids`. An item is found when some entity
  matches it.
- Noise: for each noise item of every key, the number of entities whose
  type fits and whose `name.lower()` contains some alternative of `any`
  as a whole word (`(?<!\w)<alt>(?!\w)` with the alternative lowercased
  and escaped; an empty alternative matches every name), and, with
  `no_participant`, whose `participant_id` is `None`, and, with
  `single_word`, whose stripped name has no space.
- Precision: for each `complete` scope of every key whose `source` is
  in `source_ids`, its entities are those whose type is in its `types`
  (or any type with `["*"]`) and whose sources hold its `source`; one
  is matched when it matches an expected item with that `source`.
  Over all scopes, `entities` and `matched` are summed (an entity in two
  scopes counts twice).

It returns, with keys in this order: `expected` (the number of items),
`found`, `recall` (`found / expected`, or `None` when `expected` is 0),
`missing` (ids of the items not found, in order), `found_ids` (ids of
the items found, in order), `noise` (the sum),
`noise_by_item` (`{id: count}` in item order), `facts` (the number of
`fact` rows), `entities` (the number of `entity` rows),
`precision_entities`, `precision_matched` and `precision`
(`matched / entities`, or `None` when there are none, or no scope).

## Disagreement scoring

`score_disagreements` opens `db_path` read-only and reads `discrepancy`
(`discrepancy_id`, `kind`, `claim_key`, `observed_values`, `source_ids`)
and `claim` (`claim_key`, `entity_type`, `entity_name`, `subject`,
`target_name`, `current_value`) from the `main` schema; a missing table
counts as having no rows.

- The flags are the `discrepancy` rows whose `kind` is in
  `SCORED_KINDS`, ordered by the position of the kind in
  `SCORED_KINDS`, then `discrepancy_id`. The other rows are counted by
  `kind` in `other` (`{kind: count}`, keys sorted).
- A flag's text is `" | ".join` of the non-`None` values among its
  claim's `entity_type`, `entity_name`, `subject`, `target_name` and
  `current_value` and its own `observed_values`, lowercased (a flag
  whose claim is missing uses only `observed_values`). Its sources are
  `source_ids` split at `", "`.
- An item applies to the case when `case_id` is in its `cases` (a
  false alarm without `cases` always applies). An applying item matches
  a flag when the flag's `discrepancy_id` is in its `ids`, or when the
  flag's `kind` is in its `kinds`, every keyword group of its `all` has
  an alternative that occurs in the flag's text (alternatives
  lowercased), and every entry of its `sources` is among the flag's
  sources.
- A flag's label is `real` when an expected item matches it, else
  `noise` when a false alarm matches it, else `unlabelled`.

With `key` `None`, there are no items, so every flag is `unlabelled`.
It returns, with keys in this order: `expected` (applying expected
items), `found` (those matching some flag), `recall` (`found /
expected`, or `None` when `expected` is 0), `missing` (ids not found,
in key order), `totals` and `by_kind` (`by_kind` holds one entry per
kind of `SCORED_KINDS`, in that order, and `totals` one over all
flags, each a dict `{"flags", "real", "noise", "unlabelled",
"precision", "precision_floor"}`, where `precision` is `real / (real +
noise)` and `precision_floor` is `real / flags`, each `None` when its
divisor is 0), `flags` (per flag in order, `{"discrepancy_id", "kind",
"label", "matches", "text", "sources"}`, `matches` the ids of the
expected items that match it, in key order) and `other`.

## Aggregation

`summarize(runs, key, case_id, digits=digits)` uses the ok runs only
(`n` of them). *Rounded* below means `round(x, digits)`, or `x` as it is
when `digits` is `None`.
For a metric, the summary is `{"mean", "min", "max", "stdev"}` over its
non-`None` values across the ok runs (`statistics.mean`, `min`, `max`,
`statistics.pstdev`), each rounded, or all four `None`
when there is no value. It returns, with keys in this order:

- `ok_runs`: `n`.
- `extraction`: summaries of `recall`, `noise`, `precision`, `facts`
  and `entities`, under those keys, and `found_in_runs` (`{item id:
  number of ok runs whose `found_ids` hold it}`, with every id of the
  first ok run's `found_ids`, in order, then every id of its `missing`,
  in order; an item found in every run is there with the count `n`).
- `disagreements`: summaries of `recall`, `flags` (the `totals`
  `flags`), `precision` and `precision_floor` (from `totals`).
- `stability`: with `U` the union and `I` the intersection of the sets
  of flag `discrepancy_id`s of the ok runs, `{"flags_seen": len(U),
  "in_every_run": len(I), "changed": len(U - I), "changed_share":
  len(U - I) / len(U) rounded, or None when U is empty}`.
- `baselines`: `{"every_flag": <score of U>, "majority": <score of M>}`,
  where `M` holds the ids flagged in more than half of the ok runs
  (`count * 2 > n`). A set's score takes each id's flag record from the
  first ok run that has it and gives `{"flags", "real", "noise",
  "unlabelled", "precision", "precision_floor", "recall"}`, with
  `precision` and `precision_floor` as in "Disagreement scoring",
  `recall` the number of applying expected items of `key` for `case_id`
  that appear in the `matches` of some flag of the set, divided by
  their number (`None` when 0), each fraction rounded.
- `unlabelled`: one `{"discrepancy_id", "kind", "text", "runs"}` per id
  of `U` whose label is `unlabelled`, `runs` the number of ok runs that
  have it, ordered by kind position, then id.

With no ok run, every summary's values are `None`, `found_in_runs` is
`{}`, `stability` holds 0, 0, 0 and `None`, both baselines hold 0
counts and `None` fractions, and `unlabelled` is `[]`.

## Results JSON

After all runs, `<out>/results.json` is written as
`json.dumps(results, ensure_ascii=False, indent=2) + "\n"`, where
`results` has these keys in this order: `factpull`
(`importlib.metadata.version("factpull")`, or `unknown` when it is not
installed), `started_at` and `finished_at` (from `now`, before the
first run and after the last), `runs_per_case` (`N`), `cases` (per
selected case in order, `{"id", "sources" (its source ids), "runs" (its
run records in order), "summary" (`summarize` of them, with the default
4 decimals)}`) and
`not_scored` (from the cases file).

## Results Markdown

`<out>/results.md` is UTF-8 text, every line ending in `\n`. A fraction
`x` is written `format(100 * x, ".1f") + "%"`, a count mean with
`format(x, ".1f")`, and `None` as `n/a`. Lines, in order:

```
# Factpull evaluation

Factpull <factpull>, <N> runs per case, finished <finished_at>.

## Fact extraction

| Case | Expected | Recall | Recall range | Noise | Precision |
| --- | --- | --- | --- | --- | --- |
| <id> | <expected> | <recall mean> | <recall min> to <recall max> | <noise mean> | <precision mean> |

## Disagreements

| Case | Expected | Recall | Flags | Precision | Precision floor | Changed between runs |
| --- | --- | --- | --- | --- | --- | --- |
| <id> | <expected> | <recall mean> | <flags mean> | <precision mean> | <precision_floor mean> | <changed> of <flags_seen> |

## Flags by kind

| Case | Kind | Flags | Real | Noise | Unlabelled |
| --- | --- | --- | --- | --- | --- |
| <id> | <kind> | <flags> | <real> | <noise> | <unlabelled> |

## Majority vote

| Case | Kept | Flags | Recall | Precision | Precision floor |
| --- | --- | --- | --- | --- | --- |
| <id> | every flag | <flags> | <recall> | <precision> | <precision_floor> |
| <id> | majority | <flags> | <recall> | <precision> | <precision_floor> |

## Unlabelled flags

- <id> `<discrepancy_id>` <kind>: <text> (<runs> of <ok_runs> runs)

## Not scored

- <path>: <why>
```

One table row per selected case (two in "Majority vote"). `<expected>`
is the `expected` of the case's first ok run's extraction score in
"Fact extraction" and of its disagreement score in "Disagreements", or
`n/a` with no ok run; the other values come from `summarize` of the
case's runs with `digits=None`, so each percentage is rounded once, from
the exact value, not from the 4 decimals of `results.json` (a recall of
79/108, 0.731481…, is `73.1%`, not `73.2%` from 0.7315). "Flags by
kind" has one row per case and kind of `SCORED_KINDS` with at least
one flag in some ok run, counts summed over the ok runs. A section
whose list would be empty holds the one line `None.`. When a run
failed, the line `Failed runs: <id> run <k> (exit <code>), …` (joined
by `, `) and an empty line come right after the "Factpull <factpull>"
line and its empty line.

Then stdout gets `Wrote <out>/results.json and <out>/results.md`, and
`main` returns 0 when every run was ok, else 1.
