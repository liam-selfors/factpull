# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `chat_reader.py`.

```
read_slack_export(path: str, source_id: str, *, repo_root: str = ".") -> list[Conversation]
slack_text(text: str, users: dict[str, str]) -> str
format_ts(ts: str) -> str
SKIPPED_SUBTYPES = ("channel_join", "channel_leave", "channel_topic", "channel_purpose", "channel_name")
class ChatReadError(Exception)
```

`Conversation`, `Message` and `Participant` are `conv-records`', reached
through dependency loading with `repo_root`.

## Export

`path` is a zip file whose root holds `channels.json`, `users.json`
(optional) and one folder per channel name holding `YYYY-MM-DD.json`
files. A file that is not a zip, or a zip without `channels.json` at its
root, raises `ChatReadError` with the message `<path>: not a Slack export`.

`users.json` is a list of users with `id`, `name`, `real_name` and
`profile` (`display_name`, `email`). Each user is a `Participant` with
`participant_id` `slack:<id>`, `display_name` the first non-empty of
`profile.display_name`, `real_name`, `name` and the id, `email`
`profile.email` or `None`, and `handle` `name` or `None`.

The text of every JSON file in the zip is `text-decoder` `decode(<its
bytes>, path, <its name in the zip>)` (D13), reached through dependency
loading with `repo_root`: UTF-8, UTF-16 or cp1252, with any byte-order
mark dropped and every byte it cannot read a lone surrogate, which
`conversation-pipeline` replaces. It is parsed with Python's `json`.

`channels.json` is a list of channels with `id` and `name`. Channels are
read in that order; within a channel, its day files in file name order.
Each day file is a list of message objects. An object is skipped when its
`type` is not `message`, when its `subtype` is in `SKIPPED_SUBTYPES`, or
when it has no `ts`.

## Messages

Within each day file, messages are numbered from 1 in file order,
counting skipped objects too. Each kept object becomes a `Message`:

- `message_id`: `<channel id>/<ts>`.
- `sender`: `slack:<user>`, else `slack:<bot_id>`, else `slack:unknown`.
- `sent_at`: `format_ts(ts)`, the whole seconds of `ts` as a UTC time
  written `YYYY-MM-DDTHH:MM:SSZ` (the fraction is dropped).
- `reply_to`: `<channel id>/<thread_ts>` when `thread_ts` is present and
  differs from `ts`, else `None`.
- `text`: `slack_text(text, names)`, where `names` maps each user id to
  its participant's `display_name`.
- `location`: `<channel name>/<file name> message <n>`.

## Conversations

A message that is not a reply belongs to the conversation
`<channel id>/<YYYY-MM-DD>` of its day file. A reply belongs to the
conversation of the message it replies to when that message was read,
otherwise to its own day file's conversation. Conversations appear in
order of channel, then day; each holds its messages sorted by `ts` as a
number. `medium` is `chat`, `title` `#<channel name> <YYYY-MM-DD>`,
`source_id` as given, `started_at` `conv-records`' `started_at`. A
conversation's `participants` are its senders in order of first message:
the user's `Participant` when `users.json` has it, else
`Participant(<sender>, <the id after "slack:">, None, None)`.

## `slack_text`

Replaced in this order: `<@ID>` and `<@ID|label>` by `@` plus
`users[ID]` (or the id when absent); `<#ID|name>` by `#name`;
`<!here>`, `<!channel>` and `<!everyone>` by `@here`, `@channel` and
`@everyone`; `<URL|label>` by `label`; `<URL>` by `URL`. Then `&lt;`,
`&gt;` and `&amp;` are decoded, in that order with `&amp;` last.
