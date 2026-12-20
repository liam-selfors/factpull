"""Fact extractor: turns chunks of text into facts with verified evidence."""

import dataclasses
import importlib.util
import os
import sys
from dataclasses import dataclass, field

SYSTEM_PROMPT = """\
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

"quote" must be copied exactly, character for character, from the text. It must itself state the fact, not merely sit near it, and be as short as still proves it. "confidence" is how sure you are that the text states the fact, from 0 to 1; go below 0.5 only when the text leaves it open whether the fact holds."""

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
                    "value_type": {
                        "enum": [
                            "string",
                            "integer",
                            "decimal",
                            "boolean",
                            "date",
                            "timestamp",
                            "amount",
                            "quantity",
                        ]
                    },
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

LINK_PROMPT = (
    "The numbered lines are decisions from one source, in the order they were made, "
    "each with the words that state it. Find every decision that changes, removes, "
    "reverses or replaces an earlier decision on the same subject. Return each as a "
    "link from the newer decision's number to the older decision's number, with your "
    "confidence from 0 to 1. Return no link when the later decision only adds detail "
    "or concerns another subject."
)

LINK_SCHEMA = {
    "type": "object",
    "required": ["links"],
    "additionalProperties": False,
    "properties": {
        "links": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["newer", "older", "confidence"],
                "properties": {
                    "newer": {"type": "integer"},
                    "older": {"type": "integer"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        }
    },
}


@dataclass(eq=True)
class Rejection:
    source_id: str
    chunk_index: int
    reason: str
    item: dict


@dataclass(eq=True)
class ExtractResult:
    facts: list = field(default_factory=list)
    rejected: list = field(default_factory=list)


def _get(obj, key):
    """Read `key` from a dict or an object."""
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _fold(name):
    if isinstance(name, str):
        return name.casefold()
    return name


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen":
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return os.path.dirname(directory)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def user_prompt(chunk):
    return f"Source: {_get(chunk, 'source_id')}\n\n{_get(chunk, 'text')}"


def _dedupe_key(fact):
    return [
        _get(fact, "kind"),
        _get(fact, "entity_type"),
        _get(fact, "attribute"),
        _get(fact, "value"),
        _get(fact, "value_type"),
        _get(fact, "relation"),
        _get(fact, "target_type"),
        _fold(_get(fact, "entity_name")),
        _fold(_get(fact, "target_name")),
    ]


def extract(chunks, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    records = _load("fp-records", repo_root)
    if call is None:
        call = getattr(_load("llm-client", repo_root), "call")
    fact_from_dict = getattr(records, "fact_from_dict")

    result = ExtractResult()
    seen = []
    for chunk in chunks:
        text = _get(chunk, "text")
        if not text.strip():
            continue
        source_id = _get(chunk, "source_id")
        chunk_index = _get(chunk, "index")
        chunk_start = _get(chunk, "start")
        response = call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)
        for item in _get(response, "facts"):

            def reject(reason, item=item):
                result.rejected.append(
                    Rejection(source_id=source_id, chunk_index=chunk_index, reason=reason, item=item)
                )

            quote = _get(item, "quote")
            found = text.find(quote) if quote else -1
            if found < 0:
                reject("span_not_found")
                continue
            confidence = _get(item, "confidence")
            data = {k: v for k, v in item.items() if k not in ("quote", "confidence")}
            data["evidence"] = {
                "source_id": source_id,
                "location": {
                    "start": chunk_start + found,
                    "end": chunk_start + found + len(quote),
                    "page": _get(chunk, "page"),
                },
                "quote": quote,
                "confidence": confidence,
            }
            try:
                fact = fact_from_dict(data)
            except Exception:
                reject("invalid_fact")
                continue
            if confidence < min_confidence:
                reject("low_confidence")
                continue
            key = _dedupe_key(fact)
            if key in seen:
                reject("duplicate")
                continue
            seen.append(key)
            result.facts.append(fact)
    return result


def _start(fact):
    return _get(_get(_get(fact, "evidence"), "location"), "start")


def link_supersedes(facts, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    candidates = [
        f for f in facts if _get(f, "kind") == "entity" and _get(f, "entity_type") == "decision"
    ]
    candidates.sort(key=_start)
    decisions = []
    names = set()
    for fact in candidates:
        folded = _fold(_get(fact, "entity_name"))
        if folded in names:
            continue
        names.add(folded)
        decisions.append(fact)
    if len(decisions) < 2:
        return []

    if call is None:
        call = getattr(_load("llm-client", repo_root), "call")

    listing = "\n".join(
        f'{n}. {_get(d, "entity_name")} | "{_get(_get(d, "evidence"), "quote")}"'
        for n, d in enumerate(decisions, 1)
    )
    response = call(LINK_PROMPT, listing, LINK_SCHEMA, model=model, cache_dir=cache_dir)

    out = []
    seen = set()
    for link in _get(response, "links"):
        newer = _get(link, "newer")
        older = _get(link, "older")
        confidence = _get(link, "confidence")
        if not (newer > older and older >= 1 and newer <= len(decisions)):
            continue
        if not confidence >= min_confidence:
            continue
        if (newer, older) in seen:
            continue
        seen.add((newer, older))
        newer_fact = decisions[newer - 1]
        older_fact = decisions[older - 1]
        out.append(
            dataclasses.replace(
                newer_fact,
                kind="relationship",
                entity_type="decision",
                relation="supersedes",
                target_type="decision",
                target_name=_get(older_fact, "entity_name"),
                evidence=dataclasses.replace(_get(newer_fact, "evidence"), confidence=confidence),
            )
        )
    return out
