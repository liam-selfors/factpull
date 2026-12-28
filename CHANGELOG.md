# Changelog

All notable changes to Factpull are listed here. Factpull follows
[PEP 440](https://peps.python.org/pep-0440/) versions; while it is in
alpha (`0.1.0aN`), any release may change commands, `factpull.toml` or
the tables it builds.

## Unreleased

### Changed
- `factpull correct --missing` checks the source and quote when you enter
  them: it names the kinds of source it takes, points to `--cell` for a
  table, and refuses a blank quote, a quote the source doesn't contain
  or a message it doesn't have (#68).
- The usage line of `factpull correct` shows `--cell` with a required
  value and only `--source-wrong`, and `--cell` with `--misread` or
  `--not-a-fact` says how to correct a table cell (#66). An option such
  as `--not-a-fact` is never taken as another option's value, so a
  forgotten value is reported instead of recorded.
- Factpull now uses biform-dmt 0.1.0a15. A workspace built with 0.1.0a9
  rebuilds with the same tables and rows, on DuckDB and on PostgreSQL.

## 0.1.0a9 (2026-12-28)

### Added
- `factpull correct` fixes what a source states: the source is wrong
  (`--source-wrong`), Factpull misread it (`--misread`), it isn't a fact
  (`--not-a-fact`), or a fact was missed (`--missing`). Name the fact by
  entity and attribute, by observation id, or as a table cell.
- Corrections are kept in `.factpull/ledger/corrections.jsonl`, never in
  your files, with who made them, when and why. `--withdraw` undoes one.
- The next build applies them: tables show the right value, the
  `observation` table keeps the value as stated, provenance names the
  correction, and conflicts it settles close with "source corrected".
- The new `correction` table lists every correction and whether it still
  applies. When the source is later fixed or changed, the build says so.
- A correction covers every reading of its sentence, even when it is
  quoted differently or its paragraph is renumbered. When Factpull also
  read the sentence another way, the build and `factpull discrepancies`
  give the command that corrects that reading too.
- A fact added with `--missing` appears in its type's table like an
  extracted one (a new column or row when needed), with provenance
  "entered by <you>". It conflicts with other statements like any reading,
  and stops applying when its quote leaves the source.
- Two people's different corrections of one statement stay open as a
  `correction_conflict`. A correction reopens an earlier `resolve --value`
  that chose the value it corrects.
- `factpull history` marks a corrected value with what the source stated,
  and a fact a person entered with who entered it. `factpull
  discrepancies` marks an entered statement too.
- `factpull resolve` and `factpull correct` record your login name as the
  actor unless you give `--actor`.
- Each claim has a durable name, `group_id` in the `claim` table. It stays
  the same when the claim is worded differently, found in another source,
  or loses a source. Existing workspaces get names on the next build, with
  no model call.

### Fixed
- A build no longer fails with a duplicate key when two people are named
  by one word only, such as an owner `Omar` on two rows (#65). Other
  parties keep their ids.
- Numbers with and without thousands separators (`1,000` and `1000`) now
  compare equal, so some conflicts close on the next build. Tables and
  quotes keep each source's spelling, and earlier resolutions still apply.
  `claim` and `claim_value` show such numbers without commas.
- Claim matching no longer joins two different properties just because
  they came from one sentence. The new `claim_veto` table lists each join
  it refused, and why.
- A value worded as a past figure ("we used to budget 1,000") no longer
  says its source "has no date".
- `factpull discrepancies` lists a quote read by two passes once.

## 0.1.0a8 (2026-12-25)

**Read this first when upgrading:**
- **Cells can change although no source changed.** The per-type tables
  (such as `project`) now show each fact's current value, the same as the
  `claim` table: the newest statement by date, or a value you set with
  `factpull resolve`. Before, they showed whichever value the extraction
  happened to give first. The first build after upgrading shows the newer
  value where it used to show the first one.
- **Your resolutions now reach the per-type tables**, with provenance naming
  your decision. Before, only the `claim` table had them.
- **Different people's figures stay open.** When different people give
  different values, the newest is shown but the conflict stays open; only
  the same person's later figure counts as a change.

### Fixed
- The current value of a fact is now the one stated most recently, by the
  date of the message that stated it, instead of the one most passes agreed
  on (D15). Before, adding an older email saying a project cost 1000 after
  a newer one saying 2000 made 1000 current and opened a conflict. Now
  2000 stays current, and when the same person sent both, the change from
  1000 to 2000 is accepted as a change. When different people give
  different values, the newest is shown but the conflict stays open: a
  later statement by someone else doesn't mean the first was wrong. A
  person writing from two addresses that Factpull joins counts as one. A
  mailbox whose messages aren't in date order is read by date too.
  Known limit: Factpull doesn't yet record what a figure covers, so two
  people's "revenue" for a company and for one product can be one fact.
  It shows as an open conflict, not a change.
- A value with no date, a date that can't be right (in the future, or
  before 1990), or wording such as "used to be 1000" or "instead of 1000"
  no longer replaces a dated value. It is flagged for review instead.
- When you have resolved a conflict, a newer statement with a different
  value reopens it and says so ("You resolved this to 1000 on ... A newer
  statement on ... says 2500"). Your value stays current until you decide
  again.
- Without a ledger, a per-type table cell shows the value said last.
- `factpull resolve ID --value V` on a `superseded` or `low_support` item
  now sets the value, as it already did on a `value_conflict`; before, it
  was recorded and then ignored. On items where a value can't apply
  (`unstable`, `dropped`, `contradiction`, `cross_source`, or anything
  about an entity or a relationship) it now refuses and says what to use
  instead.
- A change is now described as what was said: "Ann gave 2000 on
  2026-03-02, after 1000 on 2026-01-05", instead of "cost changed to 2000".
- `factpull history`, and the decisions and action items in `factpull
  report`, now include things the model described only by their details
  (a project's cost, say) without naming them on their own. When nothing
  matches, `history` lists the closest names.
- `factpull --help` lines every description up in one column; before,
  `discrepancies` ran into its description.

### Added
- The README says which sources need the `claude` command, exactly what
  text is sent to the model and when, which value a table shows and when
  it's flagged, how to load into PostgreSQL, and which settings in the
  generated `factpull.toml` are not used yet. A docs check runs on every
  pull request.

## 0.1.0a7 (2026-12-24)

### Added
- A build that reads conversations ends with the model usage of its calls:
  uncached input, cache writes, cache reads and output tokens. Each reply's
  usage is now kept beside it in the cache, and the line says plainly when
  replies came from the cache and so aren't counted. Cache keys are
  unchanged, and older cache entries work as before.

### Fixed
- JSON, JSON Lines, log, transcript, Slack and CSV files in UTF-16 (with or
  without a byte-order mark) or cp1252 are now read as what they are, and
  the build says so (`factpull: read <source> as <encoding>`). Before,
  UTF-16 files loaded garbage or failed, and cp1252 names came out as
  "Jos�" (D13).
- A CSV that is mostly UTF-8 with a few bad bytes is now read as UTF-8
  with those bytes replaced, instead of the whole file as cp1252, so it
  reads differently, and better.
- A name the model writes with half an emoji no longer fails the build:
  model replies are cleaned the same way as sources (D13).
- A character that isn't valid text, such as half an emoji in a truncated
  Slack export or a byte that isn't UTF-8, no longer stops the build or
  skips its source (D13). It becomes U+FFFD when the source is read, and
  the build says how many were replaced in which source and where the first
  one was. Text without one, and its cached model replies, are unchanged.

## 0.1.0a6 (2026-12-23)

### Added
- Editing a source now re-reads only the part around the edit (D12). Chunks
  end at points chosen from the text itself, and the text sent to the model
  leaves out message and paragraph numbers, so adding a message no longer
  changes every later chunk. A workspace built earlier keeps its cached
  replies until a source is edited.
- Claims keep a durable ID across passes and builds (D9). When a later
  pass names a claim differently ("jog-dial for volume", then
  "jog-dial as volume control"), it stays one claim with the same key,
  so it is no longer reported as two unstable claims, and its
  discrepancies keep their ids. Matching uses names, slots, values and
  quoted spans, without a model call. The IDs are kept in
  `.factpull/ledger/claims.jsonl`; an existing ledger is numbered on its
  first build. A joined claim keeps every wording: `claim_value` has a
  row per wording, the new `claim_join` table holds both wordings and
  quotes of each join, `observation` and `claim` have a `claim_id`
  column, and `factpull report` lists other wordings under a claim.

### Fixed
- `factpull build` with an unknown argument prints the usage line again
  (`factpull: bad argument: <x>; usage: factpull build [--workspace DIR]
  [--force] [--replace]`); 0.1.0a5 printed only the first part.

## 0.1.0a5 (2026-12-23)

### Changed
- Requires biform-dmt 0.1.0a10.
- `factpull --version` reads the version from a checkout's
  `pyproject.toml`, else from the installed distribution, instead of a
  version written into the code (D10), so a release changes no component.

### Fixed
- A workspace of only tables makes no model call again. 0.1.0a4 began
  joining the people and companies named across tables, and when names
  were left after the exact matching it sent them, from `name`-like
  columns (`name`, `company`, `first`/`last`, `email` and similar), to the
  configured model to group. That build had been entirely local before;
  without the model command it failed with `model call failed`. Tables
  are now joined by the exact rules only (equal emails, equal full names,
  equal company names once suffixes such as Corp and Ltd are dropped), and
  near matches stay apart. Workspaces with conversations or documents are
  unchanged.
- A DuckDB build keeps dmt's apply history (`dmt_audit`) across builds
  again: the rows of the previous database are copied into the new one
  before it is swapped in.
- On PostgreSQL, a build whose sources gained a column with no blanks,
  now need a generated key, renamed a column or gained a relationship
  builds in one run again. dmt now refuses to add a required column to
  a table that has rows; the build empties Factpull's tables, which it
  reloads anyway, plans again and goes on, printing
  `Emptied <n> table(s) to apply the new model: ...`.

## 0.1.0a4 (2026-12-22)

### Changed
- The DuckDB database is Factpull's alone (D7). A build deploys and loads
  into a new file and swaps it in, so a build whose sources changed shape
  no longer fails at apply, and a failed build leaves the previous
  database as it was. A build that finds tables, views or other objects
  Factpull didn't create in that file stops before changing anything and
  lists them. Keep your own work in a separate DuckDB file that attaches
  Factpull's read-only, `ATTACH 'factpull.duckdb' AS factpull
  (READ_ONLY)`, or run `factpull build --replace` to drop them.
  PostgreSQL is unchanged.
- Companies and people named in tables are joined across sources even
  when the workspace has no conversation source (#16).
- Access and leveled log times load as timestamps; provenance still
  quotes the time as the line wrote it. Syslog times, which have no year
  or zone, stay text (#20).
- Requires biform-dmt 0.1.0a5 with its PostgreSQL extra (#29). That
  release renders templates in a sandbox and escapes text in its
  importers and dbt export.

### Fixed
- After a failed build, `factpull export` describes the database as it
  is: the build puts the previous project back (#23).
- A provenance location for a whole JSON document reads `document root`
  instead of `pointer ` (#22).

## 0.1.0a3 (2026-12-21)

### Added
- `factpull export erd` writes the model as a Mermaid ERD (or DBML,
  PlantUML, DOT or SVG); `factpull export dbt` writes dbt sources,
  staging models and, with `--contracts`, contracts.

### Fixed
- Text from sources (column headers, file and sheet names, accepted
  values) and from the model's answers that contains `{{`, `{%` or `{#`
  now reaches the model, the database comments and the exports exactly
  as written.
- The PostgreSQL password in the generated `profiles.yml` survives dmt's
  reading of the file, so builds into PostgreSQL can connect again. A URL
  whose user, password or database name holds an unencoded `/`, `?`, `#`
  or `@` is refused with a message that never shows the password.
- Rebuilding into PostgreSQL works when tables refer to each other: a
  build empties its tables in one statement and checks the relationships
  once every row is loaded, in the same transaction, so a failed load
  keeps the previous rows. If one of your own tables refers to a table
  the build replaces, the build stops and names it (#25).

### Known issues
- On PostgreSQL, a model change that the rows already in a table don't
  fit (a column that loses its blanks, a new column without blanks, a
  type the old values don't fit, a renamed column, a changed key or a new
  relationship) fails until you empty that table; the previous rows are
  kept (#21). A new column
  that has blanks fails once and builds on the next run.

## 0.1.0a2 (2026-12-21)

### Added
- `factpull report`: the decisions of the last seven days (or another
  window) and every open action item, overdue ones first, with quoted
  evidence and any open discrepancies, as text or JSON.
- `factpull review`: facts stated with low confidence (below 0.7 by
  default), weakest first, with their evidence.
- `factpull history NAME`: every value an entity's facts have had, when,
  and in which source, with the decisions that replaced it.
- `factpull eval`: build the samples several times and score fact
  extraction and disagreement flags against answer keys,
  with stability between runs and a majority-vote baseline. It runs from
  a checkout, where the samples and keys are.
- Sources: JSON, JSON Lines and XML files, read as a top table plus one
  child table per nested list; and log files (JSON lines, access,
  syslog, levelled and logfmt), with tracebacks joined to their entry.
- `factpull build` stops early when no source, setting, recorded
  decision or Factpull version has changed since the last build;
  `--force` rebuilds anyway.

### Changed
- Values that say the same thing in other words, or that are not values
  of one property, are no longer reported as value conflicts.
- `factpull resolve` takes its ID before or after the options.
- Large builds load much faster and use less memory: DuckDB rows and
  provenance are bulk-loaded and streamed.
- Table provenance gives each row's line in the file or worksheet, so
  blank lines no longer shift locations.
- Built with biform-dmt 0.1.0a2.

### Fixed
- Table, column and key names stay within 63 characters, so deeply
  nested JSON no longer fails to compile.
- Links between tables match full table names, prefer a parent from the
  same source on a tie, and no longer point at tables whose key only
  counts rows.
- CSV cells of any size can be read, and cells with carriage returns or
  over 2 MB load.
- The `audio` extra pins PyAV below 19, which faster-whisper needs.

## 0.1.0a1

First alpha release.

### Added
- `factpull init`, `scan`, `build` and `query`: read sources, extract
  facts with evidence, write and deploy a dmt model, and load it.
- Sources: CSV and Excel tables; email (`.eml`, `.mbox`); Slack exports;
  meeting transcripts (`.vtt`, `.srt`); PDF, Word and HTML documents;
  audio recordings with the `audio` extra (transcribed locally with
  faster-whisper; needs Python 3.14 or earlier).
- A fact ledger that keeps every observation over time, with
  discrepancies (value conflicts, unstable, superseded, dropped,
  contradictions, cross-source) and `factpull discrepancies` /
  `factpull resolve` to review and settle them.
- Dates compare in one format, the latest decision in a source wins,
  and replaced decisions no longer show as conflicts.
- Entity resolution across channels: people and parties joined across
  email, chat, meetings, documents and tables.
