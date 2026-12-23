# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `conv_chunker.py`.

```
render(conversations: list, *, layout: int = 2) -> tuple[str, list[tuple[str, int, int]]]
chunk_conversations(conversations: list, *, max_chars: int = 6000, layout: int = 2, repo_root: str = ".") -> tuple[str, list[Chunk]]
message_at(spans: list[tuple[str, int, int]], offset: int) -> str | None
label(location: str | None) -> str
LAYOUTS = (1, 2)
```

There are two *layouts*. Layout 2, the default, renders stable labels
and cuts at content-defined points, so an edit to a source changes only
the chunks near it. Layout 1 is the layout of Factpull 0.1.0a5 and
earlier, kept so that a workspace built then keeps its cached model
replies until a source is edited (`conversation-pipeline`). A `layout`
not in `LAYOUTS` raises `ValueError`.

`conversations` are `conv-records` `Conversation` objects; only their
attributes are read, so this component does not load `conv-records`,
and any objects with these attributes work: on a conversation
`source_id`, `conversation_id`, `title`, `medium`, `participants` (a
list) and `messages` (a list, in order); on a participant
`participant_id` and `display_name`; on a message `message_id`, `sender`
(a participant id), `sent_at` (a string, inserted as given, or `None`),
`location` (a string) and `text`. No other attribute is read.
`Chunk` is `fp-records`', reached through dependency loading with
`repo_root`: from `<repo_root>/gen/fp-records/` when it exists, else from
the tool root, the parent of the `gen` directory holding
`conv_chunker.py`, reusing a module already in `sys.modules` for the same
file.

## `render`

The text is built conversation by conversation, in order. Each
conversation adds a header line `== <title> (<medium>)\n`, using the
`conversation_id` when `title` is `None` or empty, then one line per
message: `[<loc>] <name> <sent_at>: <text>\n`, where `<loc>` is the
message's `location` (layout 1) or `label(location)` (layout 2), and
in layout 2 `[<loc>] ` is left out when `<loc>` is empty; where `<name>` is the
`display_name` of the participant whose `participant_id` is the sender
(the sender itself when none matches), ` <sent_at>` is left out (with its
space) when `sent_at` is `None`, and every newline in `<text>` is replaced
by a space. A conversation after the first is preceded by one extra
`\n`. The second value lists, per message in text order,
`(message_id, start, end)`: the range of its whole line, newline
included.

## `chunk_conversations`

All conversations must have the same `source_id`, else `ValueError`.
Returns `render(conversations, layout=layout)`'s text and its chunks.
The text is cut only at line starts. A *line* is a rendered line with
its `\n`: a header line, a message line, or the empty line `\n` before
a header.

*Packing* a run of lines is greedy: a chunk takes lines while its length
stays at most `max_chars`; a single line longer than `max_chars` is a
chunk on its own.

- Layout 1: the whole text's lines are packed.
- Layout 2: the lines are first split into *segments*, and each segment
  is packed on its own, so a chunk never crosses a segment's end. A new
  segment starts before every header line except the first line, and
  after every line `L` for which `h * S < len(L) * 2**32`, where `h` is
  `int(hashlib.sha256(L.encode("utf-8")).hexdigest()[:8], 16)` and `S`
  (the segment size) is `max_chars * 5 // 3`. Whether a line ends a
  segment depends only on that line, so an edit moves at most the
  segment ends at the lines it changes, and only the chunks of the
  segments it touches change. Chunks are numbered from 0 (`index`), cover the text
with no gap or overlap, have `source_id` the conversations' source id,
`start`/`end` their range in the text, `text` that range, and `page`
`None`. No conversations give `("", [])`.

## `message_at`

Returns the `message_id` of the span whose `start <= offset < end`, or
`None` when no span holds it (a header line or blank line).

## `label`

The location without its counted parts, which change when a message,
paragraph, table or row before it is added or removed: `location` split
on `", "`; from each part, a trailing `message <n>`, `paragraph <n>`,
`table <n>` or `row <n>` (`<n>` digits, preceded by a space or at the
part's start) is removed and the part stripped; empty parts are dropped
and the rest joined with `", "`. `None` gives `""`. So `"message 12"`
gives `""`, `"help/2019-01-02.json message 185"` gives
`"help/2019-01-02.json"`, `"page 3, paragraph 2"` gives `"page 3"`,
`"table 2, row 5"` gives `""`, and `"00:01:02.500"` is unchanged.

The locations themselves are unchanged in the conversations: only the
text sent to the model leaves the counts out.
