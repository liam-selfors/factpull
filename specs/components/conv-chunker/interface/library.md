# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `conv_chunker.py`.

```
render(conversations: list) -> tuple[str, list[tuple[str, int, int]]]
chunk_conversations(conversations: list, *, max_chars: int = 6000, repo_root: str = ".") -> tuple[str, list[Chunk]]
message_at(spans: list[tuple[str, int, int]], offset: int) -> str | None
```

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
message: `[<location>] <name> <sent_at>: <text>\n`, where `<name>` is the
`display_name` of the participant whose `participant_id` is the sender
(the sender itself when none matches), ` <sent_at>` is left out (with its
space) when `sent_at` is `None`, and every newline in `<text>` is replaced
by a space. A conversation after the first is preceded by one extra
`\n`. The second value lists, per message in text order,
`(message_id, start, end)`: the range of its whole line, newline
included.

## `chunk_conversations`

All conversations must have the same `source_id`, else `ValueError`.
Returns the rendered text and its chunks. The text is cut only at line
starts. Lines are packed greedily: a chunk takes lines while its length
stays at most `max_chars`; a single line longer than `max_chars` is a
chunk on its own. Chunks are numbered from 0 (`index`), cover the text
with no gap or overlap, have `source_id` the conversations' source id,
`start`/`end` their range in the text, `text` that range, and `page`
`None`. No conversations give `("", [])`.

## `message_at`

Returns the `message_id` of the span whose `start <= offset < end`, or
`None` when no span holds it (a header line or blank line).
