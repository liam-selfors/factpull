# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `transcript_reader.py`.

```
read_transcript(path: str, source_id: str, *, repo_root: str = ".") -> Conversation
parse_timestamp(text: str) -> float
format_offset(seconds: float) -> str
class TranscriptReadError(Exception)
```

`Conversation`, `Message` and `Participant` are `conv-records`', reached
through dependency loading with `repo_root`.

## Files

The text is `text-decoder` `read_text(path)` (D13), reached through
dependency loading with `repo_root`: UTF-8, UTF-16 or cp1252, with any
byte-order mark dropped and every byte it cannot read a lone surrogate,
which `conversation-pipeline` replaces. In it `\r\n` and `\r` become
`\n`. Its extension, compared case-insensitively, picks
the format: `.vtt` must have a first line starting with `WEBVTT`, `.srt`
needs no header. Any other extension, a `.vtt` without the header, or a
file with no cue raises `TranscriptReadError` naming the path.

## Cues

The text is split into blocks at blank lines. A block whose first line
starts with `NOTE`, `STYLE` or `REGION`, or the `WEBVTT` header block,
is skipped. In any other block, the first line containing `-->` is the
timing line; lines before it (a cue number or id) are ignored, and the
lines after it, joined with one space, are the cue text; a block with no
timing line is skipped. The start and end are the text before and after
`-->`, each stripped and cut at the first space (cue settings follow),
read with `parse_timestamp`.

`parse_timestamp` accepts `HH:MM:SS.mmm`, `MM:SS.mmm` and `HH:MM:SS,mmm`
(the hour may have more than two digits) and returns seconds as a float;
anything else raises `TranscriptReadError`.

## Speakers

A cue text starting with `<v NAME>` or `<v.CLASS NAME>` has speaker
`NAME`, stripped. Otherwise, when the cue text matches
`^([^:<>]{1,40}):\s+(.+)$` and the captured name is not all digits, the
speaker is that name, stripped, and the text is the rest. Otherwise the
speaker is unknown. Then every `<...>` tag is removed from the text, the
entities `&amp;`, `&lt;`, `&gt;` and `&nbsp;` are decoded, and runs of
whitespace become one space, stripped. A cue left with empty text is
skipped.

## Conversation

Consecutive cues with the same speaker (unknown counts as one speaker)
merge into one `Message`: texts joined with one space, `start_seconds`
the first cue's start, `end_seconds` the last cue's end. Messages are
numbered from 1: `message_id` `<source_id>#<n>`, `conversation_id`
`source_id`, `sender` `speaker:<NAME>` (or `speaker:unknown`), `sent_at`
and `reply_to` `None`, `location` `format_offset(start_seconds)`.

The conversation has `conversation_id` and `source_id` `source_id`,
`medium` `meeting`, `title` the file name without its extension,
`started_at` `None`, and one `Participant` per distinct sender in order of
first message: `participant_id` the sender, `display_name` `NAME` (or
`Unknown speaker`), `email` and `handle` `None`.

`format_offset(s)` is `HH:MM:SS.mmm` with zero-padded fields, for
example `format_offset(3723.5)` is `01:02:03.500`. The offset is first
rounded to the nearest whole millisecond and then split into fields, so
rounding carries: `format_offset(59.9996)` is `00:01:00.000`.
