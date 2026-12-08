---
id: arch-dependency-loading
title: Dependency Loading
status: draft
owners: [factpull]
---

# Dependency Loading

## Purpose

How one Factpull component reaches another at run time. Every component
with a non-empty `depends_on` names this document on its interface with an
`Implements:` line, so its generator and test authors see the rule.

## Rules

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

## Change log

- Initial draft, moved out of the glossary so components without dependencies are not affected by it.
