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

Status: specs in progress; nothing generated yet.
