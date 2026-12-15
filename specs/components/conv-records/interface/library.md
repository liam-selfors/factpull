# Library

One module file, `conv_records.py`.

```
to_dict(obj: Participant | Message | Conversation) -> dict
conversation_from_dict(d: dict) -> Conversation
write_conversations(conversations: list[Conversation], path: str) -> None
read_conversations(path: str) -> list[Conversation]
started_at(messages: list[Message]) -> str | None
MEDIA = ("email", "chat", "meeting", "document")
class ConversationFormatError(ValueError)
```

`conv_records.py` defines the dataclasses `Participant`, `Message` and
`Conversation`, importable from it. Every type in `interface/data/` is a mutable dataclass (`eq=True`) with
the fields of its document, in that order, built by keyword only
(`@dataclass(kw_only=True)`: a positional argument raises `TypeError`). List fields
default to new empty lists and every other optional field to `None`.

## Dicts

`to_dict(x)` returns a dict whose keys, at every level of nesting, are in
the order of the data document; nested participants and messages become
dicts. `conversation_from_dict` rebuilds nested dicts as dataclasses.

Required keys: `Conversation.conversation_id`, `source_id`, `medium`;
`Participant.participant_id`, `display_name`; `Message.message_id`,
`conversation_id`, `sender`, `text`. Every other key may be absent or `null`
(as `to_dict` writes it) and then takes its default; a required key
that is `null` counts as missing. `conversation_from_dict` raises
`ConversationFormatError` whose message names the key when a required key
is missing, when `medium` is not in `MEDIA`, or when a value has the wrong
JSON type (strings for ids, names and text; numbers, not booleans, for the seconds;
lists for `participants` and `messages`). Keys are checked in data
document order, each nested object as a whole before the next key.

## Conversations file

UTF-8 JSON Lines: one line per conversation, in list order, each
`json.dumps(to_dict(c), ensure_ascii=False)` followed by `\n`; an empty
list writes an empty file. `read_conversations` ignores blank lines and
raises `ConversationFormatError` naming the 1-based physical line
number (blank lines count) for a line
that is not valid JSON or not a valid conversation.

## `started_at`

Returns the smallest non-null `sent_at` among `messages` (the strings
compare in time order), or `None` when there is none.
