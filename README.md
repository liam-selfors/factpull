# Factpull

Factpull reads structured, semi-structured and unstructured sources (databases,
CSV, Excel, JSON, XML, logs, documents, email and whole corpora), pulls out the
real data points with evidence for each, and builds a working data model you can
query, analyze or load into your existing tools.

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
factpull build              # read, extract, model, deploy and load
factpull query "select * from open_discrepancy"
factpull query --as-of 2026-12-20 "select * from claim"   # the tables as they were then
factpull discrepancies      # or --json for agents
factpull resolve ID --value VALUE --note "why"
factpull report             # decisions this week and open action items
factpull review             # facts stated with low confidence, weakest first
factpull history "NAME"     # every value an entity's facts have had, and where
factpull export erd         # the model as a Mermaid ERD (--format dbml|plantuml|dot|svg)
factpull export dbt         # dbt sources; --contracts adds staging models and contracts
```

Sources can be CSV and Excel tables; JSON, JSON Lines and XML files; log files; email (`.eml`, `.mbox`); Slack exports; meeting transcripts (`.vtt`, `.srt`); PDF, Word and HTML documents; and audio recordings (`.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`, `.opus`, `.webm`). Recordings are transcribed locally with faster-whisper. Its voice-activity filter needs onnxruntime, which has no wheels for Python 3.15 yet, so audio needs Python 3.14 or earlier.

### Your own tables and views

The DuckDB file (`factpull.duckdb` by default) belongs to Factpull: every build replaces it. Keep your own tables, views and macros in a separate DuckDB file that attaches Factpull's read-only:

```sql
-- in mine.duckdb, e.g. duckdb mine.duckdb
ATTACH 'factpull.duckdb' AS factpull (READ_ONLY);
CREATE VIEW big_deals AS
  SELECT * FROM factpull.main.enron_originations WHERE orig_value_usd > 1000000;
```

A build that finds objects Factpull didn't create in its own file stops before changing anything and lists them. Move them to your file, or run `factpull build --replace` to drop them. With PostgreSQL, tables you add to the schema are left alone.

### History

Each successful build also records what changed in a history beside the database: `factpull.history.duckdb` next to `factpull.duckdb`, or the schema `factpull_history` on PostgreSQL. Every tracked table has a history table of the same name, one row per version, with `recorded_from` (when Factpull recorded it), `cause` (`initial`, `source`, `model`, `correction`, `config`, `upgrade` or `rebuild`) and, for claims, `valid_from` and `valid_to` (when a source first stated the value, not when it held in the world). `factpull query` attaches the history as `history`:

```sql
-- every value one claim has had, and why it changed
SELECT recorded_from, recorded_to, cause, current_value
FROM history.claim_periods
WHERE claim_id = (SELECT claim_id FROM claim WHERE entity_name = 'remote control' LIMIT 1)
ORDER BY recorded_from;
-- what had been stated by 15:00 on 18 December, as Factpull knows it now
SELECT * FROM history.claim_value_periods
WHERE recorded_to IS NULL AND NOT deleted
  AND valid_from <= TIMESTAMPTZ '2026-12-18 15:00' AND (valid_to IS NULL OR valid_to > TIMESTAMPTZ '2026-12-18 15:00');
```

`factpull query --as-of WHEN` runs a query against the tables as they were at that moment (a bare date means the end of that day, local time). Facts, observations and runs have no history of their own: the ledger keeps them.

**History keeps deleted data.** A row removed from your sources stays in the history as an earlier version. Set `history = false` under `[output]` in `factpull.toml` to keep no history; deleting the history file starts a new one at the next build.

To remove something for good, run `factpull erase --name "Jane Doe"` (or `--key TABLE KEY` for one row) to see what would be erased, then again with `--yes`. It erases from the history, the ledger and Factpull's caches, and lists other files that still hold it, including your sources: remove it there too, or the next build reads it again. Then run `factpull build`.

Samples with their licenses are in `examples/`. `factpull eval`, run from a
checkout, builds them several times and scores fact extraction and
disagreement flags against the answer keys there (`examples/eval/`), writing
`eval-results/results.md`. The latest scores and what they do and don't show
are in [docs/eval/2026-12-21.md](docs/eval/2026-12-21.md). The keys have not
been checked by a person yet.

To work on Factpull itself, install a checkout with `pip install -e '.[dev]'`.
Releases are listed in `CHANGELOG.md`. The version is written only in
`pyproject.toml` (D10); a version bump merged to main publishes it to PyPI
(`.github/workflows/release.yml`).
