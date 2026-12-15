---
id: comp-document-reader
title: Document Reader
status: draft
owners: [factpull]
depends_on: [comp-conv-records]
realizes: [P-READ-SOURCES]
sealed: false
---

# Document Reader

## Purpose

Reads PDF, Word (`.docx`) and HTML files into one conversation of medium `document` per file, whose messages are the document's paragraphs and table rows in reading order, each with a location (page, paragraph, table and row) for evidence.

## Scope

**In scope:** the text layer of PDF pages, Word body paragraphs and tables, HTML text blocks and tables, document titles, joining wrapped PDF lines into paragraphs. **Out of scope:** scanned PDFs without a text layer (OCR comes later), images, headers and footers of Word files, comments and tracked changes, authors and dates from metadata, extracting facts.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

None.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Rationale

Documents are read as conversations so that chunking, extraction, provenance, the fact ledger, party resolution and cross-source checks apply to them unchanged (`D5`).

## Open questions

None.

## Change log

- Initial draft (2026-12-15).
