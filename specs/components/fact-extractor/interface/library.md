# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `fact_extractor.py`.

```
extract(chunks: list[Chunk], *, model: str, call=None, cache_dir: str | None = None,
        min_confidence: float = 0.5, repo_root: str = ".") -> ExtractResult
SYSTEM_PROMPT: str
SCHEMA: dict
user_prompt(chunk: Chunk) -> str
```

`Chunk`, `Fact`, `Evidence`, `Location`, `fact_from_dict` and `fact_id`
are `fp-records`'; `call` defaults to `llm-client`'s `call`; both are
reached through dependency loading with `repo_root` (from
`<repo_root>/gen/<slug>/` when it exists, else from the tool root, the
parent of the `gen` directory holding `fact_extractor.py`). `ExtractResult`
and `Rejection` are dataclasses (`eq=True`) with the fields of
`interface/data/ExtractResult.md`.

## The model call

For each chunk, in order, with non-empty stripped text:
`call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)`.
A chunk whose text is empty or only whitespace is not sent.
`user_prompt(chunk)` is `Source: <source_id>\n\n<text>`.

`SCHEMA` is exactly:

```json
{"type": "object", "required": ["facts"], "additionalProperties": false,
 "properties": {"facts": {"type": "array", "items": {
   "type": "object", "additionalProperties": false,
   "required": ["kind", "entity_type", "entity_name", "quote", "confidence"],
   "properties": {
     "kind": {"enum": ["entity", "attribute", "relationship"]},
     "entity_type": {"type": "string"}, "entity_name": {"type": "string"},
     "attribute": {"type": "string"}, "value": {"type": ["string", "number", "boolean"]},
     "value_type": {"enum": ["string", "integer", "decimal", "boolean", "date", "timestamp", "amount", "quantity"]},
     "relation": {"type": "string"}, "target_type": {"type": "string"}, "target_name": {"type": "string"},
     "quote": {"type": "string"}, "confidence": {"type": "number", "minimum": 0, "maximum": 1}}}}}}
```

`SYSTEM_PROMPT` contains literally every name written in backticks in
this paragraph and the word `exactly`. It tells the model, in this order: it extracts facts from
the text for a business database; each fact is an entity, an attribute
of an entity, or a relationship between two entities, with `entity_type`
and `relation`/`attribute` names in lower snake_case and singular; in
conversations it looks first for `decision`, `action_item` (with
attributes `owner`, `due_date` and `status` when stated), `commitment`,
`risk` and `open_question` entities named by a short phrase, and links
them to the `person`, `organization`, `product` and `project` entities
they involve, using only the relations `owned_by` (to the `person`
responsible), `raised_by` (to the `person` who said it), `decided_by`,
`involves` (to an `organization`, `product` or `project`) and, between
people and organizations, `works_for`; people are named by their full
name when the text gives it; `quote` must be copied exactly, character for character,
from the text, and be as short as still proves the fact; it gives no
fact the text does not state; `confidence` is how sure it is that the
text states the fact; the quote must itself state the fact, not merely
be near it.

## Checking each item

Each item of the returned `facts` list is handled in order:

1. Its `quote` is searched in the chunk's text with `str.find`. When it
   is not found, or is empty, it is rejected `span_not_found`.
2. A `Fact` is built with `fact_from_dict` from the item's keys other
   than `quote` and `confidence` (absent keys taking their defaults) plus
   `evidence` = `{"source_id": chunk.source_id, "location": {"start":
   chunk.start + i, "end": chunk.start + i + len(quote), "page":
   chunk.page}, "quote": quote, "confidence": confidence}`, where `i` is
   the found index. When that raises, the item is rejected `invalid_fact`.
3. When `confidence < min_confidence`, it is rejected `low_confidence`.
4. When a fact kept earlier in this call, from any chunk, has the same
   `kind`, `entity_type`, `attribute`, `value`, `value_type`, `relation`
   and `target_type`, and the same `entity_name` and `target_name` when
   both are compared with `str.casefold`, it is rejected `duplicate`.
5. Otherwise the fact is kept.

`LlmError` from `call` is not caught.
