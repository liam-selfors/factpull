# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `document_reader.py`.

```
read_document(path: str, source_id: str, *, repo_root: str = ".") -> Conversation
collapse(text: str) -> str
PARTICIPANT_NAME = "document"
BLOCK_TAGS = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "pre", "blockquote", "dt", "dd", "figcaption", "caption")
SKIP_TAGS = ("script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "button", "svg", "iframe", "head")
class DocumentReadError(Exception)
```

`Conversation`, `Message` and `Participant` are `conv-records`', reached
through dependency loading with `repo_root` (from
`<repo_root>/gen/conv-records/` when it exists, else from the tool root,
the parent of the `gen` directory holding `document_reader.py`).

`collapse(text)` replaces every run of whitespace (`str.split()` with no
argument) with one space and strips both ends: `" a \n\t b "` gives
`"a b"`.

## Conversation

The file's extension, compared case-insensitively, picks the format:
`.pdf`, `.docx`, or `.html` and `.htm`. The reader yields a title and an
ordered list of blocks, each a `(location, text)` pair whose text is
already collapsed and not empty. The result is one `Conversation` with:

- `conversation_id` and `source_id`: `source_id`;
- `medium`: `"document"`;
- `title`: the format's title (below);
- `started_at`: `None`;
- `participants`: one `Participant(participant_id="document:" + source_id,
  display_name=PARTICIPANT_NAME)`, `email` and `handle` `None`;
- `messages`: one `Message` per block, in order, the `k`-th (from 1)
  with `message_id` `f"{source_id}#{k}"`, `conversation_id` `source_id`,
  `sender` the participant's id, `text` the block's text, `location`
  the block's location, and `sent_at`, `start_seconds`, `end_seconds`
  and `reply_to` `None`.

A title is collapsed; when the format gives none, or it collapses to
`""`, the title is the file name without its last extension
(`os.path.splitext(os.path.basename(path))[0]`).

## Errors

`DocumentReadError`, whose message contains `path`, is raised when:

- the extension is none of the above;
- the file cannot be opened or parsed by its library (any exception
  from `pypdf`, `docx` or reading the file is caught and re-raised as
  `DocumentReadError`);
- a PDF is encrypted and does not open with the empty password;
- there is no block. For a PDF, the message also contains
  `"no text layer"`.

## PDF

`pypdf.PdfReader(path)`. The title is the document information's
`/Title` (`reader.metadata.title` when `reader.metadata` is not `None`).

For each page, in order, `n` from 1: its text is
`page.extract_text()` (`""` when `None`), with `\r\n` and `\r` turned
into `\n`, split into lines at `\n`. Each line is stripped; `L` is the
length of the page's longest stripped line. Lines are grouped into
paragraphs, in order:

- a line that is empty after stripping ends the current paragraph and
  is not part of any;
- any other line is added to the current paragraph (starting one when
  there is none); then, when that stripped line ends with `.`, `!`,
  `?` or `:` and its length is less than `0.7 * L`, the paragraph ends
  after it.

A paragraph's text is its stripped lines joined in order: when the text
so far ends with `-`, the character before that `-` is a letter, and
the next line starts with a lowercase letter, the `-` is removed and the
next line is appended with no space between; otherwise the lines are
joined with one space. The result is collapsed. A paragraph whose text
consists only of digits (a page number) is dropped. The remaining
paragraphs of page `n` are numbered `m` from 1 and get the location
`f"page {n}, paragraph {m}"`.

## Word

`docx.Document(path)`. The title is `core_properties.title`. The body's
child elements are visited in order: each `w:p` paragraph and each
`w:tbl` table directly in the body (nested tables, headers, footers,
footnotes and comments are not read). A paragraph's text is its
`.text`, collapsed; paragraphs whose text is `""` are skipped, and the
others are numbered `m` from 1 in body order, with location
`f"paragraph {m}"` (headings included). Tables are numbered `t` from 1
in body order and read as "Tables" states, from each row's cells'
`.text`.

## HTML

The file's bytes are parsed with `bs4.BeautifulSoup(data,
"html.parser")`. The title is the `title` element's text; when there is
none, or it collapses to `""`, the first `h1` element's text. The title
is taken before any element is removed.

Before reading, every element named in `SKIP_TAGS`, and every element
with a `hidden` attribute or an `aria-hidden` attribute equal to
`"true"`, is removed with its contents. HTML comments, CDATA and
doctype nodes are not text.

Then the remaining elements are visited in document order:

- a `table` element is read as "Tables" states: its rows are its `tr`
  elements whose nearest `table` ancestor is it, and a row's cells are
  its `th` and `td` children; a table nested in a cell is read as its
  own table, after its outer table's rows, and its text is not part of
  the outer cell. Tables are numbered `t` from 1 in document order of
  their start tags.
- an element named in `BLOCK_TAGS` that is not inside a table, and a
  `div` that is not inside a table and has no descendant `div`,
  `table` or element named in `BLOCK_TAGS`, is a text block. Its text
  is the concatenation of its descendant text strings that are not
  inside a nested text block or a table, collapsed (a `br` counts as a
  space). Text blocks whose text is `""` are skipped; the others are
  numbered `m` from 1 in document order of their start tags, with
  location `f"paragraph {m}"`.

Blocks of both kinds are ordered by the position of the element they
come from (a table's rows in row order at the table's position), so a
list item before a table comes first. A nested text block (an `li`
inside an `li`) comes after its parent block.

## Tables

A table's rows are numbered `r` from 1. Each cell's text is collapsed.
When the table has at least two rows, row 1 has at least two cells,
and every cell of row 1 is a header (an HTML `th`; in Word, always), row 1 gives the column names:
it is not a block itself, and each later row's text is
`"; ".join(f"{name}: {value}")` over its cells with non-empty text,
where `name` is the header cell's text in the same column (by
position) or `f"column {i}"` (from 1) when that header is empty or the
row is longer than the header. Otherwise each row's text is its
non-empty cell texts joined with `" | "`. A row whose text is `""` is
skipped. A row's location is `f"table {t}, row {r}"`.
