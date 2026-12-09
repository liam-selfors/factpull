# `Message`

```json
{"message_id": "<m2@example.com>", "conversation_id": "<m1@example.com>",
 "sender": "bo@example.com", "sent_at": "2025-03-01T09:30:00Z",
 "start_seconds": null, "end_seconds": null,
 "reply_to": "<m1@example.com>", "text": "Agreed, ship on Friday.",
 "location": "message 2"}
```

`sender` is a `participant_id`. `sent_at` is a UTC time written
`YYYY-MM-DDTHH:MM:SSZ`, or `null` when the source has none.
`start_seconds` and `end_seconds` are offsets into a recording (floats),
`null` for email and chat. `reply_to` is another `message_id` or `null`.
`location` says where the message is in its source file, for evidence.
