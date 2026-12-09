"""Fact extractor: turns text chunks into evidenced facts via the model."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field

SYSTEM_PROMPT = """You extract facts from text for a business database. Return every fact the text states, and nothing it does not.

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
- open_question: a question about the work left unanswered.
Do not make an entity for the conversation or meeting itself. Skip talk about the conversation itself (recording, microphones, scheduling the call, how the meeting or the team's process went, feedback on tools or rooms) unless it is the business at hand. A risk is a threat to the product, the deal or the business, not a complaint about how the work is organized.

Put numbers, dates, money and measurements in attributes, not in names: a decision "case thickness" with attribute value "2.5 cm" (value_type "quantity"), not a decision named "thickness of 2.5 cm". Name the measured dimension exactly (length, width, thickness, depth) and give each dimension its own entity.
When a later message changes, removes or reverses an earlier decision, give the later decision and link it to each earlier decision it replaces with the relation supersedes, from the newer to the older.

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

LINK_PROMPT = "The numbered lines are decisions from one source, in the order they were made, each with the words that state it. Find every decision that changes, removes, reverses or replaces an earlier decision on the same subject. Return each as a link from the newer decision's number to the older decision's number, with your confidence from 0 to 1. Return no link when the later decision only adds detail or concerns another subject."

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
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", "") or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def user_prompt(chunk):
    return f"Source: {chunk.source_id}\n\n{chunk.text}"


def _fold(s):
    return s.casefold() if isinstance(s, str) else s


def _dup_key(f):
    return (
        _get(f, "kind"), _get(f, "entity_type"), _get(f, "attribute"), _get(f, "value"),
        _get(f, "value_type"), _get(f, "relation"), _get(f, "target_type"),
        _fold(_get(f, "entity_name")), _fold(_get(f, "target_name")),
    )


def extract(chunks, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    fp = _load("fp-records", repo_root)
    if call is None:
        call = _load("llm-client", repo_root).call
    result = ExtractResult(facts=[], rejected=[])
    seen = []
    for chunk in chunks:
        if not chunk.text.strip():
            continue
        resp = call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)
        for item in _get(resp, "facts"):
            quote = _get(item, "quote")
            confidence = _get(item, "confidence")
            i = chunk.text.find(quote) if quote else -1
            if i < 0:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "span_not_found", item))
                continue
            d = {k: v for k, v in item.items() if k not in ("quote", "confidence")}
            d["evidence"] = {
                "source_id": chunk.source_id,
                "location": {"start": chunk.start + i, "end": chunk.start + i + len(quote),
                             "page": chunk.page},
                "quote": quote,
                "confidence": confidence,
            }
            try:
                fact = fp.fact_from_dict(d)
            except Exception:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "invalid_fact", item))
                continue
            if confidence < min_confidence:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "low_confidence", item))
                continue
            key = _dup_key(fact)
            if key in seen:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "duplicate", item))
                continue
            seen.append(key)
            result.facts.append(fact)
    return result


def link_supersedes(facts, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    fp = _load("fp-records", repo_root)
    if call is None:
        call = _load("llm-client", repo_root).call
    candidates = [f for f in facts
                  if _get(f, "kind") == "entity" and _get(f, "entity_type") == "decision"]
    candidates = sorted(candidates, key=lambda f: _get(_get(_get(f, "evidence"), "location"), "start"))
    decisions = []
    names = set()
    for f in candidates:
        n = _get(f, "entity_name").casefold()
        if n not in names:
            names.add(n)
            decisions.append(f)
    if len(decisions) < 2:
        return []
    lines = "\n".join(
        f'{n}. {_get(f, "entity_name")} | "{_get(_get(f, "evidence"), "quote")}"'
        for n, f in enumerate(decisions, 1)
    )
    resp = call(LINK_PROMPT, lines, LINK_SCHEMA, model=model, cache_dir=cache_dir)
    out = []
    pairs = set()
    for link in _get(resp, "links"):
        newer = _get(link, "newer")
        older = _get(link, "older")
        conf = _get(link, "confidence")
        if not (1 <= older < newer <= len(decisions)) or conf < min_confidence:
            continue
        if (newer, older) in pairs:
            continue
        pairs.add((newer, older))
        new_f = decisions[newer - 1]
        old_f = decisions[older - 1]
        ev = dict(fp.to_dict(_get(new_f, "evidence")))
        ev["confidence"] = conf
        out.append(fp.fact_from_dict({
            "kind": "relationship",
            "entity_type": "decision",
            "entity_name": _get(new_f, "entity_name"),
            "relation": "supersedes",
            "target_type": "decision",
            "target_name": _get(old_f, "entity_name"),
            "evidence": ev,
        }))
    return out
