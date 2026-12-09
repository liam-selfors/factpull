---
id: comp-email-reader
title: Email Reader
status: draft
owners: [factpull]
depends_on: [comp-conv-records]
realizes: [P-READ-SOURCES]
sealed: false
---

# Email Reader

## Purpose

Reads `.eml` files and `.mbox` mailboxes into conversations, one per email thread, with quoted replies and signatures removed so each line of a chain is read once.

## Scope

**In scope:** MIME parsing, threading by `Message-ID`, `In-Reply-To` and `References`, plain text from HTML bodies, quote and signature stripping. **Out of scope:** attachments; live mailboxes; extracting facts.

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

## Open questions

None.

## Change log

- Initial draft.
