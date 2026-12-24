# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `tree_reader.py`.

```
read_tree(path: str, *, repo_root: str = ".") -> object
class TreeReadError(Exception)
```

## Files by extension

The file name's last extension, compared case-insensitively, decides the
format: `.json` is JSON, `.jsonl` and `.ndjson` are JSON Lines, `.xml` is
XML. Any other extension raises `TreeReadError` whose message contains
`unsupported`.

## JSON and JSON Lines

- The text is `text-decoder` `read_text(path)` (D13), reached through
  dependency loading with `repo_root`: UTF-8, UTF-16 or cp1252, with any
  byte-order mark dropped and every byte it cannot read a lone surrogate,
  which `table-ingest` replaces.
- Values are parsed with Python's `json` module, with `parse_int`,
  `parse_float` and `parse_constant` each returning the literal text as a
  `str`, so `1.10` stays `"1.10"`, `7` becomes `"7"` and `NaN` becomes
  `"NaN"`. Strings, `true`, `false` and `null` parse as usual.
- `.json`: the whole text is one value, and `read_tree` returns it.
- JSON Lines: every line that is not empty after stripping whitespace is
  one value; `read_tree` returns the list of them in file order.
- A parse error raises `TreeReadError` whose message contains
  `invalid JSON` and `line <n>`, `n` the 1-based line of the file where
  the error is.

## XML

- The document is parsed without fetching anything. A document type
  declaration that declares an entity raises `TreeReadError` whose
  message contains `entity`. A malformed document raises `TreeReadError`
  whose message contains `invalid XML`.
- `read_tree` returns the root element converted as below (the root's
  own tag is not kept).
- Names: an element's or attribute's name is its local name, without any
  namespace URI or prefix.
- Converting an element: an element with no attributes and no child
  elements becomes its text, stripped of surrounding whitespace, or
  `None` when that is empty. Any other element becomes a `dict` with, in
  this order: each attribute in document order under the key
  `@<name>`, its value stripped; then each child element tag, in order
  of the tag's first appearance, under the key `<tag>`: the converted
  child when the tag occurs once among the element's children, else the
  `list` of converted children in document order; then, when the
  element's own text (the text before its first child, stripped) is not
  empty, that text under the key `#text`. Text after child elements
  (tails) is ignored.
- Comments, processing instructions and namespace declarations
  (`xmlns`, `xmlns:<prefix>`) are ignored; namespace declarations are
  not attributes.

## Test fixtures

Tests write their input files into pytest's `tmp_path`.
