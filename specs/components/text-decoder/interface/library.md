# Library

One module file, `text_decoder.py`.

```
decode(data: bytes, path: str, member: str | None = None) -> str
read_text(path: str) -> str
reads() -> list[list]
reset_reads() -> None
ENCODINGS = ("utf-8", "utf-16-le", "utf-16-be", "cp1252")
```

`read_text(path)` is `decode(<the file's bytes>, path)`.

## The rule

`decode` picks the first encoding that applies (D13):

1. **Byte-order mark.** `EF BB BF`: `utf-8`; `FF FE`: `utf-16-le`;
   `FE FF`: `utf-16-be`. The mark is dropped.
2. **UTF-16 without a mark**, only when `data` has at least 8 bytes: in
   its first 4096 bytes, when at least 40% of the bytes at odd positions
   (1, 3, …) are `00`, `utf-16-le`; else when at least 40% of those at
   even positions (0, 2, …) are, `utf-16-be`.
3. **UTF-8**, when `data.decode("utf-8")` succeeds.
4. **UTF-8 cut off inside a character**, when that decode fails with
   reason `unexpected end of data` and the error's `end` is `len(data)`,
   and either the cut tail (`data[error.start:]`) has at least 2 bytes or
   `data[:error.start]` holds a character above U+007F. So a single high
   byte at the very end of a file with no other such character is left
   to step 5.
5. Otherwise, over `text = data.decode("utf-8", "surrogateescape")`,
   *good* is the number of characters above U+007F that are not in
   `"\ud800"`–`"\udfff"`, and *bad* the number in `"\udc80"`–`"\udcff"`.
   When good is at least bad, **damaged UTF-8**: `utf-8`. Else
   `cp1252`.

The text is the bytes (after the mark) decoded with that encoding:
`utf-8` and `cp1252` with `errors="surrogateescape"`; `utf-16-le` and
`utf-16-be` with `errors="surrogatepass"`, and, when the byte count is
odd, the last byte `b` becomes the character `chr(0xDC00 + b)` at the
end. So every byte that the encoding cannot read becomes a lone
surrogate, which the callers replace with U+FFFD (D13), and a file that
is valid UTF-8 without a mark decodes exactly as `data.decode("utf-8")`.

## Reads

The module keeps one list, which `reset_reads()` empties and `reads()`
returns as a new list of new lists. Each `decode` whose encoding is not
`utf-8` appends `[path, member, encoding]`. Every component reaches the
one copy of this module (dependency loading), so the list covers every
read of a build.
