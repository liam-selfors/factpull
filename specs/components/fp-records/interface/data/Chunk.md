# `Chunk`

```json
{"source_id": "sources/memo.md", "index": 0, "start": 0, "end": 1834,
 "text": "Acme Corp hired Jane Doe ...", "page": null}
```

`start` and `end` are the chunk's range in its source's extracted text;
`len(text) == end - start`.
