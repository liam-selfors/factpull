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
| read | `source-discovery` | Walks source paths into file Sources (source id, kind, content hash) and compares them with the last run's state: new, changed, unchanged, removed. Database tables will be listed by `database-reader` (planned). | `fp-records` |
| read | `tabular-reader` | CSV, TSV and Excel sheets into a header plus rows of text cells. | — |
| read | `tree-reader` | JSON, JSON Lines and XML files into one JSON-shaped tree each, numbers kept as literal text; XML entity declarations refused. | — |
| read | `log-reader` | A log file into one record per entry: format detected from the first lines (JSON lines, access, syslog, levelled, logfmt), continuation lines joined, else one record per line. | — |
| read | `document-reader` | PDF, Word and HTML files into one conversation of medium `document` each: paragraphs and table rows as messages with page, paragraph and row locations (`D5`). | `conv-records` |
| foundation | `conv-records` | Conversation, Message and Participant data classes for email, chat and meetings; JSON Lines files. | — |
| read | `email-reader` | `.eml` and `.mbox` into conversations, threaded by headers or subject, with quotes and signatures removed. | `conv-records` |
| read | `chat-reader` | Slack export zips into conversations, one per channel and day, threads kept together. | `conv-records` |
| read | `transcript-reader` | WebVTT and SubRip meeting transcripts into speaker turns with time offsets. | `conv-records` |
| read | `audio-reader` | Meeting recordings transcribed on the local machine (faster-whisper by default) into one meeting conversation per file, segments as messages with time offsets; transcripts cached by file content. | `conv-records`, `transcript-reader` |
| read | `text-decoder` | The bytes of a text source into text by one rule (UTF-8, UTF-16 or cp1252), recording the encoding used, for every reader of JSON, logs, transcripts, Slack exports and delimited text. | — |
| read | `conv-chunker` | Conversations rendered as one text, a line per message, cut into chunks at message boundaries. | `fp-records` |
| extract | `table-profiler` | Rows into column profiles: inferred logical type, nulls, distinct counts, a primary key, inclusion dependencies between tables. | — |
| extract | `tree-flattener` | A tree into a top table and one child table per nested list, with key and link columns the profiler recognizes and a JSON pointer per cell. | — |
| extract | `llm-client` | One model call through the `claude` command with a JSON Schema and a structured reply; on-disk response cache. | — |
| extract | `fact-extractor` | Chunks into facts through `llm-client`; span verification (`D3`). | `fp-records`, `llm-client` |
| model | `conv-modeler` | Conversations and their facts into fixed conversation, message, fact, entity and link tables plus one table per entity type, with provenance. | `fp-records`, `record-loader` |
| model | `conversation-pipeline` | Reads, chunks, extracts (in one or more passes) and models every conversation and document source of a build; hands the passes to the ledger. | `email-reader`, `chat-reader`, `transcript-reader`, `document-reader`, `audio-reader`, `conv-chunker`, `fact-extractor`, `conv-modeler`, `ledger-pipeline`, `correction-ledger`, `claim-linker` |
| ledger | `fact-ledger` | Append-only workspace ledger of extraction runs, observations and audit events; claim keys. | — |
| ledger | `claim-identity` | Durable claim IDs: a later pass or run that names a claim differently keeps its ID, matched by name, slot, value and evidence span without a model; an append-only registry beside the ledger. | `fact-ledger` |
| ledger | `claim-matcher` | Canonical claim keys: names that share quoted evidence across passes merge; a model call groups attribute claims about the same property of the same thing across sources; another finds claims from different sources that contradict. | `fact-ledger`, `llm-client` |
| ledger | `discrepancy-detector` | Claims, value history, current values and the four discrepancy kinds; status from audit events. | `fact-ledger` |
| ledger | `correction-ledger` | People's corrections of what a source states, kept in `corrections.jsonl` beside the ledger; applied to a build's statements without changing the source, with a status for each. | `fact-ledger`, `discrepancy-detector`, `fp-records`, `record-loader` |
| ledger | `claim-linker` | A person's decisions that two facts are one, or one is two, applied after matching by claim ID; contradicting ones held back. | `correction-ledger`, `discrepancy-detector` |
| ledger | `ledger-modeler` | Ledger and detection into run, observation, claim, value, discrepancy, audit, open-discrepancy and claim-join tables. | `fp-records`, `record-loader` |
| ledger | `party-resolver` | People and companies across participants, fact entities and table rows: by email, by name keys, then a model call; `party` and `party_member` tables. | `fp-records`, `record-loader`, `llm-client` |
| ledger | `cross-checker` | Pairs conversation claims with table rows about the same thing and has a model judge agreement; findings become `cross_source` discrepancies. | `llm-client` |
| ledger | `ledger-pipeline` | Records a build's passes, gives claims durable IDs, matches claims, resolves parties, checks tables, detects, appends audit events, models the ledger. | `fact-ledger`, `claim-identity`, `claim-matcher`, `discrepancy-detector`, `ledger-modeler`, `party-resolver`, `cross-checker` |
| model | `table-ingest` | A build's table, tree and log sources read into tables, profiled with unique names and related; the table entities' rows with lazy provenance. | `fp-records`, `tabular-reader`, `tree-reader`, `tree-flattener`, `log-reader`, `table-profiler`, `record-loader` |
| model | `table-modeler` | Table profiles and inclusions into a LogicalModel, deterministically: one entity type per table, surrogate keys where none is found. | `fp-records`, `table-profiler` |
| model | `dmt-writer` | A LogicalModel into an output project: `models/factpull.yml`, `dmt_project.yml`, `profiles.yml`. | `fp-records` |
| model | `dmt-runner` | Runs `dmt compile`, `plan`, `apply` and `test` in the output project; parses results (`D1`). | `fp-config` |
| model | `record-loader` | Inserts entity rows and the provenance table into the target after `dmt apply`. | `fp-records`, `fp-config` |
| tasks | `scan-task` | `init` and `scan` verbs. | `fp-config`, `source-discovery` |
| tasks | `build-task` | `build` verb: the whole pipeline, tables and conversations. | `fp-config`, `source-discovery`, `table-ingest`, `table-modeler`, `dmt-writer`, `dmt-runner`, `record-loader`, `conversation-pipeline`, `party-resolver` |
| tasks | `query-task` | `query` verb. | `fp-config` |
| tasks | `export-task` | `export` verb: ERD (Mermaid, DBML, PlantUML, dot, SVG) and dbt YAML from the built dmt project, through dmt's CLI. | `fp-config`, `dmt-runner` |
| tasks | `discrepancy-task` | `discrepancies` and `resolve` verbs: discrepancies with evidence as text or JSON; decisions as ledger audit events. | `fp-config`, `fact-ledger` |
| tasks | `corrections-task` | `corrections` verb: a CSV sheet of every statement to fill in, and a filled-in sheet checked whole and recorded. | `fp-config`, `correction-ledger`, `discrepancy-task`, `tabular-reader` |
| tasks | `report-task` | `report` and `review` verbs: decisions in a window of days and open action items, each with evidence and open discrepancies; claims stated with low confidence; `history`: every value an entity's claims have had, when and where. | `fp-config`, `fact-ledger` |
| tasks | `eval-task` | `eval` verb: builds each case of sample sources several times in fresh workspaces and scores fact extraction and disagreement flags against answer keys; writes `results.json` and `results.md`. | `fp-config`, `build-task` |
| entry | `factpull-cli` | The `factpull` command: routes verbs to task `main`s by path. | — |

## Planned, not built

These rows were part of the first decomposition. None has a spec or code
yet; `entity-resolver` and `value-normalizer` are superseded by
`party-resolver`, `cross-checker` and the detector's canonical values (see
the change log), and the model is built by `table-modeler` and
`conv-modeler` instead of `schema-inferer`.

| Layer | Component | Purpose | `depends_on` |
| --- | --- | --- | --- |
| read | `database-reader` | Tables of a DuckDB, SQLite or PostgreSQL database into rows, with declared keys. | `fp-records`, `fp-config` |
| read | `chunker` | Text into overlapping chunks at paragraph boundaries. | `fp-records` |
| extract | `value-normalizer` | Dates, timestamps, amounts with currency, quantities with units, booleans into canonical values. | `fp-records` |
| extract | `entity-resolver` | Merges facts that name the same entity into one entity key per entity. | `fp-records`, `value-normalizer` |
| model | `schema-inferer` | Profiles and resolved facts into a LogicalModel; merges entity types across sources; repairs from dmt compile errors. | `fp-records`, `table-profiler`, `llm-client` |

## Rules

- A component reaches a dependency only as
  `specs/architecture/dependency-loading.md` states, and names that
  document with `Implements:` on its interface.
- Only `llm-client` calls a model. Only `dmt-runner` starts `dmt`.
- Only `database-reader` (planned), `record-loader`, `query-task`,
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
- Corrections (2026-12-26, D16): `correction-ledger`; `factpull correct` records them, a build applies them and lists them in the `correction` table.
- Sheets of corrections (2026-12-26, D23): `corrections-task`.
- Joining and separating facts (2026-12-26, D24): `claim-linker`; `factpull correct --same` and `--different` record the decisions.
- Docs: rows never built moved to "Planned, not built"; `text-decoder` added to the table.
