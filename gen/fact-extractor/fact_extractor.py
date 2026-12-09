"""Fact extractor: turns chunks of text into span-verified facts with evidence."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

SYSTEM_PROMPT = (
    "You extract facts from the text for a business database. "
    "Each fact is an entity, an attribute of an entity, or a relationship "
    "between two entities, with `entity_type` and `relation`/`attribute` names "
    "in lower snake_case and singular. "
    "In conversations, look first for `decision`, `action_item` (with attributes "
    "`owner`, `due_date` and `status` when stated), `commitment`, `risk` and "
    "`open_question` entities named by a short phrase, and link them to the "
    "`person`, `organization`, `product` and `project` entities they involve, "
    "using only the relations `owned_by` (to the `person` responsible), "
    "`raised_by` (to the `person` who said it), `decided_by`, `involves` (to an "
    "`organization`, `product` or `project`) and, between people and "
    "organizations, `works_for`. "
    "Name people by their full name when the text gives it. "
    "The `quote` must be copied exactly, character for character, from the text, "
    "and be as short as still proves the fact. "
    "Give no fact the text does not state. "
    "`confidence` is how sure you are that the text states the fact. "
    "The quote must itself state the fact, not merely be near it."
)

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
    here = Path(os.path.abspath(__file__))
    return next(p.parent for p in here.parents if p.name == "gen")


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(str(_tool_root()), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def user_prompt(chunk):
    return f"Source: {chunk.source_id}\n\n{chunk.text}"


def _casefold(name):
    return name.casefold() if name is not None else None


def _dedupe_key(fact):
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
    fact_from_dict = _get(records, "fact_from_dict")

    result = ExtractResult()
    seen = []
    for chunk in chunks:
        if not chunk.text.strip():
            continue
        response = call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)
        for item in _get(response, "facts"):
            def reject(reason, item=item):
                result.rejected.append(
                    Rejection(
                        source_id=chunk.source_id,
                        chunk_index=chunk.index,
                        reason=reason,
                        item=item,
                    )
                )

            quote = _get(item, "quote")
            confidence = _get(item, "confidence")
            i = chunk.text.find(quote)
            if not quote or i < 0:
                reject("span_not_found")
                continue
            d = {k: v for k, v in item.items() if k not in ("quote", "confidence")}
            d["evidence"] = {
                "source_id": chunk.source_id,
                "location": {
                    "start": chunk.start + i,
                    "end": chunk.start + i + len(quote),
                    "page": chunk.page,
                },
                "quote": quote,
                "confidence": confidence,
            }
            try:
                fact = fact_from_dict(d)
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
