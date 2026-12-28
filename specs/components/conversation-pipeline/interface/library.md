# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `conversation_pipeline.py`.

```
MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat",
               "application/pdf": "document", "text/html": "document",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
               "audio/wav": "audio", "audio/mpeg": "audio", "audio/mp4": "audio", "audio/flac": "audio",
               "audio/ogg": "audio", "audio/webm": "audio"}
is_conversation_source(source) -> bool
build_conversations(sources: list, *, model: str | None, cache_dir: str | None = None, max_chars: int = 6000,
                    min_confidence: float = 0.5, reserved: list[str] = (), call=None, passes: int = 1,
                    ledger_dir: str | None = None, now: str | None = None, tables: list[dict] = (),
                    repo_root: str = ".") -> ConvBuild
prompt_version(repo_root: str = ".") -> str
```

`ConvBuild` is a dataclass (`eq=True`) with the fields of
`interface/data/ConvBuild.md`, in that order. A source is read through
its attributes `source_id`, `path` and `media_type`, and, when
`ledger_dir` is given, `content_hash`.
`now` is a UTC time `YYYY-MM-DDTHH:MM:SSZ`; when it is `None`, the
current UTC time, read once from the clock and written that way, is
used wherever `now` is passed on.
`is_conversation_source` is true when its `media_type` is a key of
`MEDIA_TYPES`. Every dependency is reached through dependency loading
with `repo_root` (from `<repo_root>/gen/<slug>/` when it exists, else
from the tool root, the parent of the `gen` directory holding
`conversation_pipeline.py`).

## Steps

For each conversation source, in `source_id` order (others are ignored):

1. Read: `email` → `email-reader` `read_email(path, source_id)`;
   `transcript` → `[transcript-reader read_transcript(path, source_id)]`;
   `chat` → `chat-reader` `read_slack_export(path, source_id)`;
   `document` → `[document-reader read_document(path, source_id)]`;
   `audio` → `[audio-reader read_audio(path, source_id, cache_dir=cache_dir)]`
   (transcripts are cached beside the model replies). When the
   reader raises, the source is added to `skipped` as `[source_id,
   str(error)]` and the next source is handled.
1a. Clean (D13): every code point from `"\ud800"` to `"\udfff"` (a lone
   surrogate, which a JSON `\ud83d` escape or a reader's
   `surrogateescape` decoding leaves, and which UTF-8 cannot encode) in
   every `str` field of the source's `Conversation`s, their `Message`s
   and their `Participant`s is replaced by U+FFFD, in place, before any
   later step. A `str` without one is unchanged. When any was replaced, `[source_id, <n>, <location>]`
   is appended to `replaced`: `<n>` the number of code points replaced
   in the source, `<location>` the (clean) `location` of the first
   message, in conversation then message order, whose fields held one,
   or `None` when none did.
2. Chunk: the *layout* is 1 when `model` and `cache_dir` are not `None`
   and, for the chunks `K1` of `conv-chunker`
   `chunk_conversations(conversations, max_chars=max_chars, layout=1)`,
   `fact-extractor` `is_cached(K1, model=model, cache_dir=<the pass's
   cache_dir>)` is true for every pass `p` from 1 to `passes` (the pass
   cache directories of step 4); else it is 2. So a source a workspace
   read before layout 2 keeps its chunks, and makes no model call,
   until it is edited. The chunks are `chunk_conversations(conversations,
   max_chars=max_chars, layout=<the layout>)`, and the spans those of
   `render(conversations, layout=<the layout>)`.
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
4. Passes, only when `model` is not `None`: step 3 is pass 1; for each
   `p` from 2 to `passes`, step 3 is repeated with `cache_dir`
   `os.path.join(cache_dir, f"pass-{p}")` (`None` when `cache_dir` is
   `None`). Only pass 1's kept facts and rejections go into the model and
   the counts. Every pass adds, in source then pass order, an extraction
   `{"source_id": <source_id>, "pass_no": p, "prompt_version":
   prompt_version(repo_root), "facts": [[dataclasses.asdict(fact),
   message_id], ...]}` over that pass's kept facts and their pairs, in
   order.

*Added facts* (with `ledger_dir`): each `correction-ledger`
`in_force(read(ledger_dir))` record of verb `missing` whose target's
source was read here and whose quote is in `<texts>` (as `apply` checks)
gives a pair, in record order: `fp-records` `Fact(kind="attribute",
value=<its value>, value_type="string", evidence=Evidence(location=Location(),
confidence=1.0, ...))`, other fields the target's, and its `message_id`;
modeled like extracted facts, but not in `extractions` or the counts.
`<texts>` maps `(source_id, message_id)` to each message's `text`, and
`(source_id, None)` to its source's message texts joined by `\n`.

Then `conv-modeler` `model_conversations(all conversations, all
(fact, message_id) pairs followed by the added pairs, reserved=reserved)`
over every source read, in order, gives `model` and `batches`; when `ledger_dir` is given,
`reserved` here is followed by `ledger-pipeline`'s `LEDGER_TABLES`.

When `ledger_dir` is given, `ledger-pipeline`
`record_and_detect(extractions, {source_id: content_hash of each
conversation source, read or skipped}, ledger_dir=ledger_dir,
model_name=model, now=now, reserved=<reserved followed by the
conversation model's entity type names>, match_model=model,
cache_dir=cache_dir, participants=<one dict per row of the
conversation model's "participant" batch, keyed by its columns>,
entities=<likewise for its "entity" batch>, tables=tables, said=<said>, correct=<correct>)` follows, passing `call=call`
only when `call` is not `None`, where `<correct>` is a function of a ledger returning `correction-ledger`
`apply(<that ledger>, <the same content hashes>, correction-ledger read(ledger_dir), texts=<texts>)`; `ledger` is its
`LedgerBuild`, its model's entity types and relationships are appended
to the conversation model's, and its batches to the conversation
batches. Then, the conversation model's batches are replaced by
those of `conv-modeler` `model_conversations(<the same arguments>,
current=<current>)`, where `<current>` has, for each (fact,
message_id) pair given to it, in order, `[claim_key, *ledger.current[claim_key],
<correction>]` when the pair's claim key (`ledger.fact_claims` of its source's pass-1
extraction, at the pair's position in it) is a key of `ledger.current`,
else `None`, with `<correction>` `ledger.fact_corrections` at the same
place (`None` when it has none); an added pair's is `[k,
*ledger.current[k], {"correction_id", "actor", "at", "value", "added":
True}]` (from its record), `k` the `claim_key` of the ledger's
`observation` batch row `correction:<its id>`, or `None` without that row
or `k` in `ledger.current`;
the model and the ledger's batches are unchanged. So every typed table cell shows its claim's current
value (D15), and its provenance names a correction that gave it.
Otherwise `ledger` is `None`.

`<said>` has, for each conversation of every source read, in order,
`said[<its source_id>][<message_id>] = [<the message's sent_at, else
the conversation's started_at>, "time", <the message's sender>]` for
each of its messages for which one of those is not `None`; a source
with no such message has no entry. `ledger-pipeline` turns each sender
into its party, so a later value is a change only when the same person
gave the earlier one.

`prompt_version(repo_root)` is the first 12 lowercase hex characters of
the SHA-256 of `fact-extractor`'s `SYSTEM_PROMPT + "\n" + LINK_PROMPT +
"\n" + json.dumps([SCHEMA, LINK_SCHEMA], sort_keys=True)`, so it
changes whenever the extraction prompts or schemas change. `sources` counts the sources read,
`conversations` and `messages` what they hold, `facts` the facts kept,
`rejected` the extractor's rejections, and `rejected_by_reason` their
count per `reason`, with keys in sorted order and only reasons that
occur.

`LlmError` from extraction is not caught.
