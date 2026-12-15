# `Conversation`

```json
{"conversation_id": "<m1@example.com>", "source_id": "sources/q1.mbox",
 "medium": "email", "title": "Launch date", "started_at": "2025-03-01T09:00:00Z",
 "participants": [Participant, ...], "messages": [Message, ...]}
```

`medium` is one of `email`, `chat`, `meeting`, `document`. `started_at` is the
earliest non-null `sent_at` of its messages, or `null`. `participants` and
`messages` are lists of the other two types.
