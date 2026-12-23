---
id: arch-factpull-decomposition
title: Factpull Component Decomposition
status: draft
owners: [factpull]
---

# Factpull Component Decomposition

## Purpose

The one place Factpull's component decomposition is declared and changed.
Components are a flat namespace; the layers below are for reading only.

## Layers and components

| Layer | Component | Purpose | `depends_on` |
| --- | --- | --- | --- |
| foundation | `fp-records` | Source, Location, Chunk, Fact, Evidence and LogicalModel data classes; JSON (de)serialization. | — |
| foundation | `fp-config` | `factpull.toml`: source paths, connections, model provider and names, chunk size, target. | — |
| read | `source-discovery` | Walks source paths into file Sources (source id, kind, content hash) and compares them with the last run's state: new, changed, unchanged, removed. Database tables are listed by `database-reader`. | `fp-records` |
| read | `tabular-reader` | CSV, TSV and Excel sheets into a header plus rows of text cells. | — |
| read | `database-reader` | Tables of a DuckDB, SQLite or PostgreSQL database into rows, with declared keys. | `fp-records`, `fp-config` |
| read | `tree-reader` | JSON, JSON Lines and XML files into one JSON-shaped tree each, numbers kept as literal text; XML entity declarations refused. | — |
| read | `log-reader` | A log file into one record per entry: format detected from the first lines (JSON lines, access, syslog, levelled, logfmt), continuation lines joined, else one record per line. | — |
| read | `document-reader` | PDF, Word and HTML files into one conversation of medium `document` each: paragraphs and table rows as messages with page, paragraph and row locations (`D5`). | `conv-records` |
| foundation | `conv-records` | Conversation, Message and Participant data classes for email, chat and meetings; JSON Lines files. | — |
| read | `email-reader` | `.eml` and `.mbox` into conversations, threaded by headers or subject, with quotes and signatures removed. | `conv-records` |
| read | `chat-reader` | Slack export zips into conversations, one per channel and day, threads kept together. | `conv-records` |
| read | `transcript-reader` | WebVTT and SubRip meeting transcripts into speaker turns with time offsets. | `conv-records` |
| read | `audio-reader` | Meeting recordings transcribed on the local machine (faster-whisper by default) into one meeting conversation per file, segments as messages with time offsets; transcripts cached by file content. | `conv-records`, `transcript-reader` |
| read | `conv-chunker` | Conversations rendered as one text, a line per message, cut into chunks at message boundaries. | `fp-records` |
| read | `chunker` | Text into overlapping chunks at paragraph boundaries. | `fp-records` |
| extract | `table-profiler` | Rows into column profiles: inferred logical type, nulls, distinct counts, a primary key, inclusion dependencies between tables. | — |
| extract | `tree-flattener` | A tree into a top table and one child table per nested list, with key and link columns the profiler recognizes and a JSON pointer per cell. | — |
| extract | `llm-client` | One model call through the `claude` command with a JSON Schema and a structured reply; on-disk response cache. | — |
| extract | `fact-extractor` | Chunks into facts through `llm-client`; span verification (`D3`). | `fp-records`, `llm-client` |
| extract | `value-normalizer` | Dates, timestamps, amounts with currency, quantities with units, booleans into canonical values. | `fp-records` |
| extract | `entity-resolver` | Merges facts that name the same entity into one entity key per entity. | `fp-records`, `value-normalizer` |
| model | `conv-modeler` | Conversations and their facts into fixed conversation, message, fact, entity and link tables plus one table per entity type, with provenance. | `fp-records`, `record-loader` |
| model | `conversation-pipeline` | Reads, chunks, extracts (in one or more passes) and models every conversation and document source of a build; hands the passes to the ledger. | `email-reader`, `chat-reader`, `transcript-reader`, `document-reader`, `audio-reader`, `conv-chunker`, `fact-extractor`, `conv-modeler`, `ledger-pipeline` |
| ledger | `fact-ledger` | Append-only workspace ledger of extraction runs, observations and audit events; claim keys. | — |
| ledger | `claim-identity` | Durable claim IDs: a later pass or run that names a claim differently keeps its ID, matched by name, slot, value and evidence span without a model; an append-only registry beside the ledger. | `fact-ledger` |
| ledger | `claim-matcher` | Canonical claim keys: names that share quoted evidence across passes merge; a model call groups attribute claims about the same property of the same thing across sources; another finds claims from different sources that contradict. | `fact-ledger`, `llm-client` |
| ledger | `discrepancy-detector` | Claims, value history, current values and the four discrepancy kinds; status from audit events. | `fact-ledger` |
| ledger | `ledger-modeler` | Ledger and detection into run, observation, claim, value, discrepancy, audit, open-discrepancy and claim-join tables. | `fp-records`, `record-loader` |
| ledger | `party-resolver` | People and companies across participants, fact entities and table rows: by email, by name keys, then a model call; `party` and `party_member` tables. | `fp-records`, `record-loader`, `llm-client` |
| ledger | `cross-checker` | Pairs conversation claims with table rows about the same thing and has a model judge agreement; findings become `cross_source` discrepancies. | `llm-client` |
| ledger | `ledger-pipeline` | Records a build's passes, gives claims durable IDs, matches claims, resolves parties, checks tables, detects, appends audit events, models the ledger. | `fact-ledger`, `claim-identity`, `claim-matcher`, `discrepancy-detector`, `ledger-modeler`, `party-resolver`, `cross-checker` |
| model | `table-ingest` | A build's table, tree and log sources read into tables, profiled with unique names and related; the table entities' rows with lazy provenance. | `fp-records`, `tabular-reader`, `tree-reader`, `tree-flattener`, `log-reader`, `table-profiler`, `record-loader` |
| model | `table-modeler` | Table profiles and inclusions into a LogicalModel, deterministically: one entity type per table, surrogate keys where none is found. | `fp-records`, `table-profiler` |
| model | `schema-inferer` | Profiles and resolved facts into a LogicalModel; merges entity types across sources; repairs from dmt compile errors. | `fp-records`, `table-profiler`, `llm-client` |
| model | `dmt-writer` | A LogicalModel into an output project: `models/factpull.yml`, `dmt_project.yml`, `profiles.yml`. | `fp-records` |
| model | `dmt-runner` | Runs `dmt compile`, `plan`, `apply` and `test` in the output project; parses results (`D1`). | `fp-config` |
| model | `record-loader` | Inserts entity rows and the provenance table into the target after `dmt apply`. | `fp-records`, `fp-config` |
| model | `history-store` | Append-only history of the model's tables beside the current database (D8): durable row keys, a version per changed row with when it was recorded, when a source stated it and why; refuses an unreadable or newer history; the tables as of a moment. | — |
| model | `history-eraser` | Erases chosen keys, or every key whose history mentions a name, from the history for good: a preview, a history written afresh, counts-only log. | `history-store` |
| tasks | `scan-task` | `init` and `scan` verbs. | `fp-config`, `source-discovery` |
| tasks | `build-task` | `build` verb: the whole pipeline, tables and conversations. | `fp-config`, `source-discovery`, `table-ingest`, `table-modeler`, `dmt-writer`, `dmt-runner`, `record-loader`, `conversation-pipeline`, `party-resolver`, `history-store` |
| tasks | `query-task` | `query` verb, also as of a moment from the history. | `fp-config`, `history-store` |
| tasks | `export-task` | `export` verb: ERD (Mermaid, DBML, PlantUML, dot, SVG) and dbt YAML from the built dmt project, through dmt's CLI. | `fp-config`, `dmt-runner` |
| tasks | `discrepancy-task` | `discrepancies` and `resolve` verbs: discrepancies with evidence as text or JSON; decisions as ledger audit events. | `fp-config`, `fact-ledger` |
| tasks | `report-task` | `report` and `review` verbs: decisions in a window of days and open action items, each with evidence and open discrepancies; claims stated with low confidence; `history`: every value an entity's claims have had, when and where. | `fp-config`, `fact-ledger` |
| tasks | `erase-task` | `erase` verb: a key or a name out of the history, the ledger, the claim registry and the caches, with a preview, and a list of other copies left. | `fp-config`, `fact-ledger`, `claim-identity`, `history-store`, `history-eraser` |
| tasks | `eval-task` | `eval` verb: builds each case of sample sources several times in fresh workspaces and scores fact extraction and disagreement flags against answer keys; writes `results.json` and `results.md`. | `fp-config`, `build-task` |
| entry | `factpull-cli` | The `factpull` command: routes verbs to task `main`s by path. | — |

## Rules

- A component reaches a dependency only as
  `specs/architecture/dependency-loading.md` states, and names that
  document with `Implements:` on its interface.
- Only `llm-client` calls a model. Only `dmt-runner` starts `dmt`.
- Only `database-reader`, `record-loader`, `history-store`, `history-eraser`, `erase-task`, `query-task`,
  `discrepancy-task`, `report-task` and `eval-task` open database
  connections.
- Only task components and `factpull-cli` read `sys.argv`, write to
  stdout, or set an exit code.
- Third-party packages allowed at run time: `PyYAML`, `duckdb`,
  `psycopg`, `openpyxl`, `pypdf`, `python-docx`, `beautifulsoup4`, `faster-whisper` (optional, for audio),
  `anthropic`; and the `dmt` command on `PATH`.

## Change log

- Initial draft.
- Conversation layer: conv-records, email-reader, chat-reader, transcript-reader (meetings, chat and email; plan doc 2026-12-09). conv-chunker added; llm-client runs `claude -p` with the person's login (2026-12-09) and needs no config. Source kinds stay as fp-records has them: conversations are `text` (`.eml`, `.mbox`, `.vtt`, `.srt`) or `tree` (`.zip`), told apart by media type.
- conv-modeler and conversation-pipeline; build reads conversation sources too.
- Disagreement as data (2026-12-09): fact-ledger, discrepancy-detector, ledger-modeler, ledger-pipeline; extraction passes (`[extract] passes`).
- Claim matching across names (2026-12-10): claim-matcher; detector stops flagging instability that only echoes an unstable entity.
- Dropped claims, contradictions across types and sources, order-free current-value tie-break (2026-12-12).
- Cleanup (2026-12-12): one contradiction per entity pair; build applies destructive plans (D4, works around dmt#25).
- Entity resolution and cross-source checks (2026-12-12): party-resolver, cross-checker; detector kind `cross_source`. The planned `entity-resolver` and `value-normalizer` rows are superseded by these.
- Documents (2026-12-15): `document-reader` reads PDF, Word and HTML into conversations of medium `document` (`D5`); plain text and Markdown stay unread for now.
- Discrepancy verbs (2026-12-20): `discrepancy-task` lists discrepancies for people and agents and records decisions in the ledger.
- Audio (2026-12-20): `audio-reader` transcribes recordings locally; source kind `audio`.
- Outputs and review (2026-12-21): `report-task` prints decisions and open action items for a week and lists claims stated with low confidence.
- Evaluation (2026-12-21): `eval-task` scores Factpull against the answer keys in `examples/` (`examples/eval/cases.json`, `examples/eval/disagreement-key.json`).
- Durable claim IDs (2026-12-23, D9): `claim-identity`; ledger-pipeline gives each observation its ID before matching; ledger-modeler adds `claim_join` and a value row per wording.
- History (2026-12-23, D8): `history-store` keeps the model's tables' history beside the database; build records it, query reads it.
- Erasing (2026-12-23, D8): `history-eraser` and `erase-task`; a workspace lock keeps builds and erases apart.
