# Glossary

Canonical vocabulary for this project's specs: every spec uses these terms as defined here.

- **Factpull** — the tool this corpus specifies: it reads sources, pulls
  facts out of them and builds a dmt project that models them, run as the
  `factpull` command.
- **dmt** — Liam Selfors' data-model-as-code tool. Factpull reaches it only
  through the `dmt` command line (`D1`); Factpull never loads dmt's code.
- **Workspace** — a directory holding a `factpull.toml` file; the unit one
  `factpull` run reads from and writes to.
- **Source** — one input Factpull reads: a file, or a table of a database
  named by a connection string. Every source has a source id, a kind and a
  content hash.
- **Source id** — a source's stable identifier: its path relative to the
  workspace with `/` separators for a file, or `db:<connection name>/<schema>.<table>`
  for a database table.
- **Source kind** — exactly one of `table` (CSV, TSV, Excel sheet,
  database table), `tree` (JSON, JSONL, XML), `log` (line-oriented log
  text) and `text` (plain text, Markdown, HTML, PDF, Word, email).
- **Content hash** — the lowercase hex SHA-256 of a file's bytes, or of a
  database table's canonical row dump.
- **Location** — where in a source a value sits: for a table, a row number
  (1-based, excluding the header) and column name; for a tree, a JSON
  pointer (RFC 6901); for a log or text, a 0-based character offset range
  `[start, end)` into the source's extracted text, plus a page number when
  the source is paged.
- **Chunk** — a contiguous span of a text source's extracted text, at most
  the configured chunk size, that the fact extractor reads in one model call.
- **Fact** — one data point pulled from a source: an entity type, an
  entity key, an attribute name and value, or a relationship between two
  entity keys, together with its evidence.
- **Evidence** — the source id, location and quoted span (the exact source
  text the fact was read from) behind a fact, plus a confidence in `[0, 1]`.
  Facts read deterministically from tables and trees have confidence 1.
- **Entity type** — a kind of thing facts describe (for example
  `company`), named in lower snake_case; it becomes one dmt entity.
- **Entity key** — the value that identifies one entity of a type after
  resolution; it becomes the entity's primary key value.
- **Logical model** — Factpull's in-memory model of entity types, their
  fields (name, logical type, nullability, description), primary keys and
  relationships, before it is written as dmt model files.
- **Logical type** — a column type in dmt's type language (`string(n)`,
  `integer`, `bigint`, `decimal(p,s)`, `boolean`, `date`, `timestamp_tz`,
  `json`), as dmt's model file format defines it.
- **Provenance table** — the table `factpull_provenance` Factpull loads
  beside the modelled tables: one row per loaded value, naming the entity,
  key, field and the evidence it came from.
- **Run directory** — `<workspace>/.factpull/`, where a run keeps its
  cache and intermediate artifacts; never committed.
- **Output project** — the dmt project Factpull writes, by default at
  `<workspace>/model/`.
- **Slug** — a component's id without the `comp-` prefix (`fp-records` for
  `comp-fp-records`). Its module file sits directly in `gen/<slug>/`, named
  after the slug with `-` replaced by `_` (`gen/fp-records/fp_records.py`).
- **Dependency loading** — how one component reaches another at run time:
  by file path, from `<repo_root>/gen/<slug>/` when that directory exists,
  otherwise from the same path under the tool root (the parent of the
  nearest directory named `gen` above the loading module's own file),
  never by a bare `import` of the dependency's module name. The search
  for a `gen` directory stops at the filesystem root. When `sys.modules`
  already holds a module under the dependency's module name whose
  `__file__` resolves to the same file, that module is used and the file
  is not executed again; otherwise the newly loaded module is stored in
  `sys.modules` under that name. Every component therefore shares one
  copy of each dependency, and its classes. Every library function that
  loads a dependency takes a keyword `repo_root` defaulting to the
  current working directory.
