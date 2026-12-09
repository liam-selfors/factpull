"""Fact extractor: turns chunks of text into span-verified facts via the model."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any

SYSTEM_PROMPT = (
    "You extract facts from the text for a business database. "
    "Each fact is an entity, an attribute of an entity, or a relationship "
    "between two entities. Give entity_type, relation and attribute names in "
    "lower snake_case and singular. "
    "In conversations, look first for decision, action_item (with attributes "
    "owner, due_date and status when stated), commitment, risk and "
    "open_question entities, each named by a short phrase, and link them to "
    "the person, organization, product and project entities they involve. "
    "The quote must be copied exactly, character for character, from the "
    "text, and be as short as still proves the fact. "
    "Give no fact the text does not state. "
    "confidence is how sure you are that the text states the fact."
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
                            "string", "integer", "decimal", "boolean",
                            "date", "timestamp", "amount", "quantity",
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
    item: Any


@dataclass(eq=True)
class ExtractResult:
    facts: list = field(default_factory=list)
    rejected: list = field(default_factory=list)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _as_dict(obj):
    if isinstance(obj, dict):
        return obj
    return dict(vars(obj))


def user_prompt(chunk):
    return f"Source: {chunk.source_id}\n\n{chunk.text}"


def extract(chunks, *, model, call=None, cache_dir=None, min_confidence=0.5, repo_root="."):
    records = _load("fp-records", repo_root)
    if call is None:
        call = _load("llm-client", repo_root).call
    result = ExtractResult()
    seen = set()
    for chunk in chunks:
        if not chunk.text.strip():
            continue
        response = call(SYSTEM_PROMPT, user_prompt(chunk), SCHEMA, model=model, cache_dir=cache_dir)
        for item in _get(response, "facts"):
            quote = _get(item, "quote")
            confidence = _get(item, "confidence")
            i = chunk.text.find(quote)
            if i < 0 or quote == "":
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "span_not_found", item))
                continue
            d = {k: v for k, v in _as_dict(item).items() if k not in ("quote", "confidence")}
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
                fact = records.fact_from_dict(d)
            except Exception:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "invalid_fact", item))
                continue
            if confidence < min_confidence:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "low_confidence", item))
                continue
            fid = records.fact_id(fact)
            if fid in seen:
                result.rejected.append(Rejection(chunk.source_id, chunk.index, "duplicate", item))
                continue
            seen.add(fid)
            result.facts.append(fact)
    return result
