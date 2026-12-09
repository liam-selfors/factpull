# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `email_reader.py`.

```
read_email(path: str, source_id: str, *, repo_root: str = ".") -> list[Conversation]
clean_body(text: str) -> str
html_to_text(html: str) -> str
class EmailReadError(Exception)
```

`Conversation`, `Message` and `Participant` are `conv-records`', reached
through dependency loading with `repo_root`.

## Files

The file's extension, compared case-insensitively, picks the format:
`.eml` is one message (`email.message_from_bytes` with
`email.policy.default`), `.mbox` is a Unix mailbox read with
`mailbox.mbox`, its messages in file order. Any other extension, or a file
that cannot be read, raises `EmailReadError` naming the path. Messages are
numbered from 1 in file order; `location` is `message <n>`.

## Each message

- `message_id`: the `Message-ID` header with surrounding whitespace
  removed; when absent or empty, `<source_id>#<n>`.
- `reply_to`: the `In-Reply-To` header stripped, else the last id in
  `References`, else `None`.
- Thread root: the first id in `References` (split on whitespace), else
  `In-Reply-To`. A message with neither header is threaded by subject:
  its thread key is its `Subject` with leading `Re:`, `Fwd:` and `Fw:`
  prefixes removed as for `title` (see "Conversations"), lowercased, with
  runs of whitespace made one space; all such messages with the same
  non-empty key share one root, the `message_id` of the one among them
  with the earliest `sent_at` (messages without one last, file order
  among equals). A message with no `Subject` header, or one that is
  empty or only whitespace, has the empty key; a message with neither
  header and the empty key is its own root. Messages with the same root form one conversation whose
  `conversation_id` is the root.
- `sender`: the `From` address, lowercased, as the participant id.
- `sent_at`: the `Date` header parsed with
  `email.utils.parsedate_to_datetime`, converted to UTC and written
  `YYYY-MM-DDTHH:MM:SSZ`; a date without a zone is taken as UTC; a missing
  or unparseable date gives `None`.
- `text`: `clean_body` of the first `text/plain` body part; when there is
  none, `clean_body(html_to_text(...))` of the first `text/html` part;
  when there is neither, the empty string.

## Conversations

Conversations are in the order their first message appears in the file.
Messages within one are sorted by `sent_at`, messages without one last,
keeping file order among equals. `medium` is `email`; `source_id` as
given; `started_at` is `conv-records`' `started_at(messages)`; `title` is
the `Subject` of the conversation's first message in file order with any run of leading `Re:`, `Fwd:` or
`Fw:` prefixes (case-insensitive, each followed by optional spaces)
removed and the result stripped, or `None` when there is no subject.

`participants` holds one `Participant` per distinct lowercased address in
`From`, then `To`, then `Cc` of each message, in message order and first
appearance: `participant_id` and `email` are the lowercased address,
`display_name` is the first non-empty display name given for that
address in those headers, in the same order; else, for a sender, the
first message's `X-From` header from that address, cleaned, when
non-empty; else the address. `handle` is `None`. Cleaning an `X-From`
value: remove any `<...>` part and any `@` with what follows it, remove
double quotes, strip; then when the result has exactly one comma, swap the
parts around it (`Kitchen, Louise` becomes `Louise Kitchen`, stripped and
joined by one space).

## `clean_body`

1. Replace `\r\n` and `\r` with `\n`.
2. Cut the text at the first line that is exactly `-- ` or `--`
   (a signature), or that, once leading and trailing whitespace is
   removed, matches `On .+ wrote:`, starts with `-----Original Message-----`
   or `----- Forwarded by`, or consists only of ten or more `-` or `_`
   characters (a mobile or Notes signature rule); or the first line that
   starts with `To:` followed by a tab (a Lotus Notes reply header),
   after leading spaces. That line and everything after it are dropped. For the `To:` case, the up to two non-empty lines directly
   above it (the quoted sender's name and date) are dropped too.
3. Drop every line whose first non-space character is `>`.
4. Remove trailing whitespace from every line, replace each run of three or
   more consecutive newlines with two, and strip the result.

## `html_to_text`

Parses with `html.parser.HTMLParser`. Text inside `script` and `style`
is dropped; character references are decoded and each non-breaking
space (U+00A0) becomes a space; each `br`, and each start
or end of `p`, `div`, `li`, `tr` and `h1`–`h6`, inserts a newline; runs of
spaces and tabs within a line become one space; each line is stripped.
