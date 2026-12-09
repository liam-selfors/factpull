# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `conversation_pipeline.py`.

```
MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat"}
is_conversation_source(source) -> bool
build_conversations(sources: list, *, model: str | None, cache_dir: str | None = None, max_chars: int = 6000,
                    min_confidence: float = 0.5, reserved: list[str] = (), call=None, repo_root: str = ".") -> ConvBuild
```

`ConvBuild` is a dataclass (`eq=True`) with the fields of
`interface/data/ConvBuild.md`, in that order. A source is read through
its attributes `source_id`, `path` and `media_type`.
`is_conversation_source` is true when its `media_type` is a key of
`MEDIA_TYPES`. Every dependency is reached through dependency loading
with `repo_root` (from `<repo_root>/gen/<slug>/` when it exists, else
from the tool root, the parent of the `gen` directory holding
`conversation_pipeline.py`).

## Steps

For each conversation source, in `source_id` order (others are ignored):

1. Read: `email` → `email-reader` `read_email(path, source_id)`;
   `transcript` → `[transcript-reader read_transcript(path, source_id)]`;
   `chat` → `chat-reader` `read_slack_export(path, source_id)`. When the
   reader raises, the source is added to `skipped` as `[source_id,
   str(error)]` and the next source is handled.
2. Chunk: `conv-chunker` `chunk_conversations(conversations,
   max_chars=max_chars)`, and its spans from `render(conversations)`.
3. Extract, only when `model` is not `None`: `fact-extractor`
   `extract(chunks, model=model, cache_dir=cache_dir,
   min_confidence=min_confidence)`, passing `call=call` only when `call`
   is not `None`; then `fact-extractor` `link_supersedes(kept facts,
   model=model, cache_dir=cache_dir, min_confidence=min_confidence)`
   (again passing `call` only when given), whose facts are appended to
   the kept facts and counted with them. Each kept fact is paired with `conv-chunker`
   `message_at(spans, fact.evidence.location.start)`: the evidence range
   is already an offset into the rendered text, so this is the message
   whose rendered line holds the start of its quote.

Then `conv-modeler` `model_conversations(all conversations, all
(fact, message_id) pairs, reserved=reserved)` over every source read, in
order, gives `model` and `batches`. `sources` counts the sources read,
`conversations` and `messages` what they hold, `facts` the facts kept,
`rejected` the extractor's rejections, and `rejected_by_reason` their
count per `reason`, with keys in sorted order and only reasons that
occur.

`LlmError` from extraction is not caught.
