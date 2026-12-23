# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `fact_extractor.py`.

```
extract(chunks: list[Chunk], *, model: str, call=None, cache_dir: str | None = None,
        min_confidence: float = 0.5, repo_root: str = ".") -> ExtractResult
SYSTEM_PROMPT: str
SCHEMA: dict
user_prompt(chunk: Chunk) -> str
is_cached(chunks: list[Chunk], *, model: str, cache_dir: str, repo_root: str = ".") -> bool
link_supersedes(facts: list[Fact], *, model: str, call=None, cache_dir: str | None = None,
                min_confidence: float = 0.5, repo_root: str = ".") -> list[Fact]
LINK_PROMPT: str
LINK_SCHEMA: dict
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

`SYSTEM_PROMPT` is exactly the text of this block (no leading or trailing newline):

```text
You extract facts from text for a business database. Return every fact the text states, and nothing it does not.

Each fact is one of:
- entity: something named exists (kind "entity").
- attribute: an entity has a value (kind "attribute", with "attribute" and "value", and "value_type" when it is a date, timestamp, amount, quantity, number or boolean).
- relationship: an entity is linked to another (kind "relationship", with "relation", "target_type" and "target_name").
Use lower snake_case, singular names for entity types, attributes and relations.

In conversations (email, chat, meetings), look first for these entity types, each named by a short phrase:
- decision: something the participants agreed or settled, named by what was chosen. A proposal, a question, an opinion, a score or rating, or a status check ("costs are within budget") is not a decision, and neither is a topic with no choice stated.
- action_item: a task someone is to do. Give attributes owner, due_date and status when the text states them.
- commitment: a promise one party makes to another.
- risk: a concern about the work or the business.
- open_question: a question about the work, answered or not.
- answer: in a help channel, an answer or fix offered to an open_question.
In a help or question-and-answer channel, also give answer entities: an answer or fix someone offers, named by what it says to do, linked to the open_question it answers with the relation answers. There, what one person says they will try or do for themselves is not a decision or an action_item, and a bug someone reports is an open_question, not a risk.
Do not make an entity for the conversation or meeting itself. Skip talk about the conversation itself (recording, microphones, pens, notes, scheduling the call, how the meeting or the team's process went, feedback on tools or rooms) unless it is the business at hand. A risk is a threat to the product, the deal or the business, not a complaint about how the work is organized.

A size, price, cost or date the participants settle on is a decision: one decision per measured dimension, with the value as an attribute. A cost overrun or budget gap is a risk, with the amount as an attribute. Scores or ratings a team gives its own work are not facts to extract.
Put numbers, dates, money and measurements in attributes, not in names: a decision "case thickness" with attribute value "2.5 cm" (value_type "quantity"), not a decision named "thickness of 2.5 cm". Name the measured dimension exactly (length, width, thickness, depth) and give each dimension its own entity.
When a later message changes, removes or reverses an earlier decision, give the later decision and link it to each earlier decision it replaces with the relation supersedes, from the newer to the older.

Link these to the person, organization, product and project entities they involve, using only these relations:
- owned_by: the person responsible for an action_item or commitment.
- raised_by: the person who raised a risk or open_question.
- decided_by: the person who made or confirmed a decision, only when the text shows who decided.
- involves: an organization, product or project the item concerns.
- works_for: a person to an organization.
- supersedes: a decision to the earlier decision it replaces.
- answers: an answer to the open_question it answers.
Name people by their full name when the text gives it. Make a person entity only for someone who takes part in the conversation or who owns, raises, decides or commits to something; skip names mentioned only in passing.

"quote" must be copied exactly, character for character, from the text. It must itself state the fact, not merely sit near it, and be as short as still proves it. "confidence" is how sure you are that the text states the fact, from 0 to 1; go below 0.5 only when the text leaves it open whether the fact holds.
```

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

## `link_supersedes`

Finds decisions that a later decision replaces, across all chunks of a
source, which one chunk at a time cannot see. The decisions are the
facts of kind `entity` and entity type `decision`, in order of
`evidence.location.start` (ties in list order), without repeats of the
same name compared with `str.casefold`. With fewer than two, it returns
`[]` without calling the model. Otherwise it makes one call:
`call(LINK_PROMPT, <list>, LINK_SCHEMA, model=model, cache_dir=cache_dir)`
where `<list>` has one line per decision, `<n>. <entity_name> | "<quote>"`
with `n` from 1, joined by `\n`. `LINK_SCHEMA` is exactly

```json
{"type": "object", "required": ["links"], "additionalProperties": false,
 "properties": {"links": {"type": "array", "items": {"type": "object", "additionalProperties": false,
   "required": ["newer", "older", "confidence"],
   "properties": {"newer": {"type": "integer"}, "older": {"type": "integer"},
                  "confidence": {"type": "number", "minimum": 0, "maximum": 1}}}}}}
```

and `LINK_PROMPT` is exactly the text of this block:

```text
The numbered lines are decisions from one source, in the order they were made, each with the words that state it. Find every decision that changes, removes, reverses or replaces an earlier decision on the same subject. Return each as a link from the newer decision's number to the older decision's number, with your confidence from 0 to 1. Return no link when the later decision only adds detail or concerns another subject.
```

Each returned link with `newer > older`, both between 1 and the number
of decisions, and `confidence >= min_confidence` gives one fact, in the
order returned and without repeats: kind `relationship`, entity type
`decision`, entity name the newer decision's, relation `supersedes`,
target type `decision`, target name the older decision's, and evidence
the newer decision's evidence with `confidence` the link's. Other links
are dropped. `LlmError` is not caught.

## `is_cached`

True when, for every chunk whose text is not empty after stripping
(the chunks `extract` would send), the file
`<cache_dir>/<k[:2]>/<k>.json` exists, with `k` `llm-client`
`cache_key(model, SYSTEM_PROMPT, user_prompt(chunk), SCHEMA)`: so
`extract` with that `cache_dir` would make no call for them. It only
checks that the files exist; it reads none and calls nothing.
