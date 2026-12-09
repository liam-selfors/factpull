"""Fact extractor: turns text chunks into evidence-backed facts via the model."""

import dataclasses
import importlib.util
import os
import sys

SYSTEM_PROMPT = """You extract facts from text for a business database. Return every fact the text states, and nothing it does not.

Each fact is one of:
- entity: something named exists (kind "entity").
- attribute: an entity has a value (kind "attribute", with "attribute" and "value", and "value_type" when it is a date, timestamp, amount, quantity, number or boolean).
- relationship: an entity is linked to another (kind "relationship", with "relation", "target_type" and "target_name").
Use lower snake_case, singular names for entity types, attributes and relations.

In conversations (email, chat, meetings), look first for these entity types, each named by a short phrase:
- decision: something the participants agreed or settled. A proposal, a question, an opinion or a rating is not a decision.
- action_item: a task someone is to do. Give attributes owner, due_date and status when the text states them.
- commitment: a promise one party makes to another.
- risk: a concern about the work or the business.
- open_question: a question about the work left unanswered.
Skip talk about the conversation itself (recording, microphones, scheduling the call) unless it is the business at hand.

Put numbers, dates, money and measurements in attributes, not in names: a decision "case height" with attribute value "2.5 cm" (value_type "quantity"), not a decision named "height of 2.5 cm".
When a later message changes or reverses an earlier decision, give the later one and link it to the earlier one with the relation supersedes.

Link these to the person, organization, product and project entities they involve, using only these relations:
- owned_by: the person responsible for an action_item or commitment.
- raised_by: the person who raised a risk or open_question.
- decided_by: the person who made or confirmed a decision, only when the text shows who decided.
- involves: an organization, product or project the item concerns.
- works_for: a person to an organization.
- supersedes: a decision to the earlier decision it replaces.
Name people by their full name when the text gives it.

"quote" must be copied exactly, character for character, from the text. It must itself state the fact, not merely sit near it, and be as short as still proves it. "confidence" is how sure you are that the text states the fact, from 0 to 1."""

SCHEMA = {
    "type": "object",
    "required": ["facts"],
    "additionalProperties": False,
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "entity_type", "entity_name", "quote", "confidence"],
                "properties": {
                    "kind": {"enum": ["entity", "attribute", "relationship"]},
                    "entity_type": {"type": "string"},
                    "entity_name": {"type": "string"},
                    "attribute": {"type": "string"},
                    "value": {"type": ["string", "number", "boolean"]},
                    "value_type": {"enum": ["string", "integer", "decimal", "boolean", "date",
                                            "timestamp", "amount", "quantity"]},
                    "relation": {"type": "string"},
                    "target_type": {"type": "string"},
                    "target_name": {"type": "string"},
                    "quote": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        }
    },
}


@dataclasses.dataclass(eq=True)
class Rejection:
    source_id: str
    chunk_index: int
    reason: str
    item: dict


@dataclasses.dataclass(eq=True)
class ExtractResult:
    facts: list
    rejected: list


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def user_prompt(chunk):
    return "Source: " + str(_get(chunk, "source_id")) + "\n\n" + _get(chunk, "text")


def _casefold(name):
    if name is None:
        return None
    return name.casefold()


def _dedup_key(fact):
    return (
        _get(fact, "kind"),
        _get(fact, "entity_type"),
        _get(fact, "attribute"),
        _get(fact, "value"),
        _get(fact, "value_type"),
        _get(fact, "relation"),
        _get(fact, "target_type"),
        _casefold(_get(fact, "entity_name")),
        _casefold(_get(fact, "target_name")),
    )


def extract(chunks, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    records = _load("fp-records", repo_root)
    if call is None:
        call = _get(_load("llm-client", repo_root), "call")

    facts = []
    rejected = []
    seen = []

    for chunk in chunks:
        text = _get(chunk, "text")
        if not text.strip():
            continue
        source_id = _get(chunk, "source_id")
        chunk_index = _get(chunk, "index")
        response = call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)
        for item in _get(response, "facts"):
            quote = _get(item, "quote")
            confidence = _get(item, "confidence")
            i = text.find(quote) if quote else -1
            if i == -1:
                rejected.append(Rejection(source_id=source_id, chunk_index=chunk_index,
                                          reason="span_not_found", item=item))
                continue
            d = {k: v for k, v in item.items() if k not in ("quote", "confidence")}
            start = _get(chunk, "start") + i
            d["evidence"] = {
                "source_id": source_id,
                "location": {"start": start, "end": start + len(quote), "page": _get(chunk, "page")},
                "quote": quote,
                "confidence": confidence,
            }
            try:
                fact = records.fact_from_dict(d)
            except Exception:
                rejected.append(Rejection(source_id=source_id, chunk_index=chunk_index,
                                          reason="invalid_fact", item=item))
                continue
            if confidence < min_confidence:
                rejected.append(Rejection(source_id=source_id, chunk_index=chunk_index,
                                          reason="low_confidence", item=item))
                continue
            key = _dedup_key(fact)
            if key in seen:
                rejected.append(Rejection(source_id=source_id, chunk_index=chunk_index,
                                          reason="duplicate", item=item))
                continue
            seen.append(key)
            facts.append(fact)

    return ExtractResult(facts=facts, rejected=rejected)
