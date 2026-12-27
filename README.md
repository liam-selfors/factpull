<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/liam-selfors/factpull/main/.github/logo-on-dark.svg">
  <img src="https://raw.githubusercontent.com/liam-selfors/factpull/main/.github/logo.svg" alt="Factpull logo" width="301">
</picture>

# Factpull

Factpull reads structured, semi-structured and unstructured files (CSV, Excel,
JSON, XML, logs, documents, email, chat exports, meeting transcripts and
recordings), pulls out the real data points with evidence for each, and builds a
working data model you can query, analyze or load into your existing tools.
Reading databases directly is planned but not built: `[[connections]]` in
`factpull.toml` is not read yet.

**Status: alpha.** Commands, settings and the tables Factpull writes may still
change between releases; see the [changelog](https://github.com/liam-selfors/factpull/blob/main/CHANGELOG.md).

It is built on [dmt](https://github.com/liam-selfors/dmt): Factpull writes a dmt
project, and dmt validates, deploys and tests it.

## How this repository is built

Factpull is developed spec-first with [hotdocs](https://github.com/liam-selfors/hotdocs).
`specs/` is the source of truth. `gen/` (the components) and `verification/`
(their tests) are generated from it and never edited by hand.

- Product capabilities: `specs/product/`
- Component decomposition: `specs/architecture/factpull-decomposition.md`
- Decisions: `specs/decisions/`

## Using it

```
pip install --pre factpull  # or: brew install liam-selfors/factpull/factpull
                            # add 'factpull[audio]' to read meeting recordings
factpull init               # factpull.toml and a sources folder
factpull scan               # the sources found, and what changed since the last build
factpull build              # read, extract, model, deploy and load
factpull query "show tables"
factpull query "select * from factpull_provenance limit 5"   # where each value came from
factpull discrepancies      # or --json for agents
factpull resolve ID --value VALUE --note "why"
factpull corrections export # every statement in a CSV sheet, to correct many at once
factpull report             # decisions this week and open action items
factpull review             # facts stated with low confidence, weakest first
factpull history "NAME"     # every value an entity's facts have had, and where
factpull export erd         # the model as a Mermaid ERD (--format dbml|plantuml|dot|svg)
factpull export dbt         # dbt sources; --contracts adds staging models and contracts
factpull eval               # from a checkout: score extraction against the answer keys
```

With conversations or documents among the sources, the build also writes
`claim`, `discrepancy` and `open_discrepancy`, for example
`factpull query "select * from open_discrepancy"`.

Sources can be CSV and Excel tables; JSON, JSON Lines and XML files; log files; email (`.eml`, `.mbox`); Slack exports; meeting transcripts (`.vtt`, `.srt`); PDF, Word and HTML documents; and audio recordings (`.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`, `.opus`, `.webm`). Recordings are transcribed locally with faster-whisper. Its voice-activity filter needs onnxruntime, which has no wheels for Python 3.15 yet, so audio needs Python 3.14 or earlier.

### Which value a table shows, and when it's flagged

When sources say different things about one fact, the `claim` table and the
per-type tables (such as `project`) show one value:

1. a value someone set with `factpull resolve ID --value VALUE` (a newer
   statement that disagrees reopens it, but the value stays until someone
   decides again);
2. otherwise the newest statement, by the date of the message or meeting that
   made it. Within one file, the one said last counts.

Values written differently but equal count as one: dates in any of the usual
spellings, and numbers with or without thousands separators (`1,000` and
`1000`). The `claim` and `claim_value` tables hold the compared value
(`2026-01-05`, `1000`); the per-type tables and provenance hold the source's
own spelling.

Statements without a date, with a date that can't be right (in the future, or
before 1990), or worded as a past figure ("used to be 1000", "instead of 1000")
never replace a dated value.

`factpull discrepancies` lists what needs a look:

- **The same person gave a newer value:** treated as a change and listed as
  accepted, for example "Ann gave 2000 on 2026-03-02, after 1000 on 2026-01-05".
- **Different people, or sources with no known author, gave different values:**
  an open conflict. The newest is shown, but nothing says it changed: one of
  them may be wrong, or they may mean different things.
- **A newer statement contradicts a value you set:** the conflict reopens, and
  your value stays until you decide again.

To settle one, run `factpull resolve ID --value VALUE --note "why"`; the next
build shows that value, and its provenance names your decision. A rebuild can
change cells even when no source changed, when the rules that choose them
change between releases; the changelog says when.

### Correcting what a source says

When a source is wrong, say so; the source file isn't changed:

```
factpull correct "Project Alpha" cost 1800 --source-wrong --note "per invoice"
factpull correct --cell contracts ALD-1 value 1000 --note "signed copy says 1,000"
factpull correct --withdraw ID --note "the forecast was right"
```

`factpull correct NAME ATTRIBUTE VALUE` finds the statement by the entity's
name. When several sources state it, it lists them (source, sender, date and
quote) and asks you to name one with `--id`. Say what is wrong:
`--source-wrong` (the source states the wrong value), `--misread` (the source
is right and Factpull read it wrong) or `--not-a-fact`; without one it asks.
`--missing` adds a fact a source states that wasn't extracted. Each
correction records who made it (your login name, or `--actor`), when and
why, and the next build applies it: the tables show the right value, the
`observation` table keeps the value as stated beside it, provenance names the
correction, and a conflict it settles closes with "source corrected". The
`correction` table lists every correction and whether it still applies: when
the source is later fixed, or now states something else, the build says so
instead of applying it. When two people correct one statement differently,
neither applies until one is withdrawn. Table cells can be corrected in
tables that have a key column.

A value you type is shown as you typed it, and a correction still applies when
the source is read again and its sentence is quoted another way, or when an
edit above it moved its paragraph. A cell correction that its column can't hold,
or one of the key column, isn't applied, and the build says why. If you had
earlier set the same wrong value with `factpull resolve --value`, correcting its
source reopens that decision.

To correct many statements at once, use a sheet:

```
factpull corrections export --file review.csv     # --source or --claim ID for fewer rows
factpull corrections apply review.csv
```

The sheet has one row per statement, with its source, sender, date, quote and
value. Rows of one message stand together, and `same_sentence` names the other
readings of the same sentence, which need a row of their own. Fill in `verb` (`source_wrong`, `misread` or `not_a_fact`), `right_value`
and `note` for the ones that are wrong and leave the rest empty. `apply` checks
every row before it records anything. It refuses the sheet, listing the lines,
when a row can't be right, when a spreadsheet program has changed a value or a
date can be read two ways, or when a statement is no longer in the last build
(`--skip-stale` records the others). Applying a sheet twice changes nothing, and
emptying or removing a row doesn't undo a correction. Save the sheet as CSV;
Excel workbooks aren't read yet.

Facts named differently (a "deadline" in one mail, a "due date" in another)
are matched into one claim. Each claim keeps a durable name, `group_id` in
the `claim` table, that stays the same across rebuilds, renamings and
sources coming and going. When the model groups two facts that the data
shows are different (both read from one subject at once, values of
different kinds, or one sentence giving both), they are kept apart, and the
`claim_veto` table lists each such pair and why.

When matching gets it wrong, say so:

```
factpull correct --same ID ID --note "the deadline is the due date"
factpull correct --different ID ID --note "two contracts named Alder"
```

An ID is a fact's `group_id` in the `claim` table, or a `claim_id` or
`observation_id` in the `observation` table (`factpull discrepancies --json`
lists observation ids too). Joined
facts become one, so values that differ now show as a conflict; separated ones
stop conflicting. The decision holds on every later build, whatever matching
finds, and `factpull correct --withdraw ID` gives back both facts as they were,
with the corrections made in the meantime. A joined or separated fact is
resolved on its own: earlier `resolve` decisions about its parts don't carry
over. When two people's decisions contradict each other, none of them applies
until one is withdrawn. What this doesn't do yet: divide what one source says
about one name, or give two things with one name two rows in the per-type
tables.

### The model, and what is sent to it

Tables (CSV, Excel), JSON, XML and logs are read without a model. Conversations,
documents and recording transcripts are read by a model through the `claude`
command (Claude Code), which must be installed and signed in. Factpull removes
`ANTHROPIC_API_KEY` from that command's environment, so the command uses its own
sign-in. `provider = "none"` under `[model]` turns the model off: conversations
and documents are still loaded as messages, without facts. The `schema_model`,
`api_key_env` and `overlap_chars` settings in the generated `factpull.toml` are
not used yet.

What leaves your machine, and only when the sources include conversations,
documents or recordings and the model is on:

- **Fact extraction:** each chunk of a conversation or document: its source
  path, the conversation's title, and each message's sender name, time and text
  (quoted replies and signatures in email are removed first). Recordings are
  transcribed locally with faster-whisper; only the transcript is sent.
- **Decision links:** the names of the decisions found, each with its quote.
- **Claim matching, contradictions and value judgements:** extracted facts
  (entity, attribute, value), each with its quote and source path.
- **Party matching:** the names and email addresses of the people and
  organizations found, including those in table rows (columns such as name,
  email, owner or company).
- **Cross-source checks:** an extracted fact with its quote, and up to five
  table rows that look related to it, with all their non-empty cells.

A workspace with only tables, JSON, XML and logs makes no model calls. Replies
are cached in the workspace, and a cached request isn't sent again. What the
model's provider does with the text is governed by your Claude account's terms.

### PostgreSQL

To load into PostgreSQL instead of DuckDB, install `pip install --pre
'factpull[postgres]'` and set, in `factpull.toml`:

```toml
[output]
target = "postgres"
postgres_url = "postgresql://user:${PGPASSWORD}@localhost:5432/facts"
```

`${NAME}` is read from the environment. Tables go into the `public` schema. The
Homebrew install leaves out psycopg's binary build, so it can't load into
PostgreSQL; use pip for that.

### Your own tables and views

The DuckDB file (`factpull.duckdb` by default) belongs to Factpull: every build replaces it. Keep your own tables, views and macros in a separate DuckDB file that attaches Factpull's read-only:

```sql
-- in mine.duckdb, e.g. duckdb mine.duckdb
ATTACH 'factpull.duckdb' AS factpull (READ_ONLY);
CREATE VIEW big_deals AS
  SELECT * FROM factpull.main.enron_originations WHERE orig_value_usd > 1000000;
```

A build that finds objects Factpull didn't create in its own file stops before changing anything and lists them. Move them to your file, or run `factpull build --replace` to drop them. With PostgreSQL, tables you add to the schema are left alone.

Samples with their licenses are in `examples/`. `factpull eval`, run from a
checkout, builds them several times and scores fact extraction and
disagreement flags against the answer keys there (`examples/eval/`), writing
`eval-results/results.md`. The latest scores and what they do and don't show
are in [docs/eval/2026-12-21.md](https://github.com/liam-selfors/factpull/blob/main/docs/eval/2026-12-21.md);
they were measured on Factpull 0.1.0a2, an earlier release. The keys have not
been checked by a person yet.

To work on Factpull itself, install a checkout with `pip install -e '.[dev]'`.
Releases are listed in the [changelog](https://github.com/liam-selfors/factpull/blob/main/CHANGELOG.md). The version is written only in
`pyproject.toml` (D10); a version bump merged to main publishes it to PyPI
([release.yml](https://github.com/liam-selfors/factpull/blob/main/.github/workflows/release.yml)).
