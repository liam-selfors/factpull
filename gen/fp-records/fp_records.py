"""Factpull records: data passed between stages, with JSON round trips."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

SOURCE_KINDS = ("table", "tree", "log", "text")
FACT_KINDS = ("entity", "attribute", "relationship")
VALUE_TYPES = (
    "string", "integer", "decimal", "boolean",
    "date", "timestamp", "amount", "quantity",
)


class RecordFormatError(ValueError):
    """A record dict or facts file line does not match its data document."""


@dataclass(kw_only=True)
class Source:
    source_id: str
    kind: str
    path: Optional[str] = None
    content_hash: str
    media_type: Optional[str] = None
    meta: dict = field(default_factory=dict)


@dataclass(kw_only=True)
class Location:
    row: Optional[int] = None
    column: Optional[str] = None
    pointer: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    page: Optional[int] = None


@dataclass(kw_only=True)
class Chunk:
    source_id: str
    index: int
    start: int
    end: int
    text: str
    page: Optional[int] = None


@dataclass(kw_only=True)
class Evidence:
    source_id: str
    location: Location
    quote: str
    confidence: float = 1.0


@dataclass(kw_only=True)
class Fact:
    kind: str
    entity_type: str
    entity_name: str
    attribute: Optional[str] = None
    value: Any = None
    value_type: Optional[str] = None
    target_type: Optional[str] = None
    target_name: Optional[str] = None
    relation: Optional[str] = None
    evidence: Evidence


@dataclass(kw_only=True)
class Field:
    name: str
    type: str
    nullable: bool = True
    description: Optional[str] = None
    accepted_values: Optional[list] = None


@dataclass(kw_only=True)
class EntityType:
    name: str
    description: Optional[str] = None
    primary_key: list = field(default_factory=list)
    fields: list = field(default_factory=list)
    source_ids: list = field(default_factory=list)


@dataclass(kw_only=True)
class Relationship:
    name: str
    from_entity: str
    from_fields: list
    to_entity: str
    to_fields: list
    nullable: Optional[bool] = None


@dataclass(kw_only=True)
class LogicalModel:
    entity_types: list = field(default_factory=list)
    relationships: list = field(default_factory=list)


# ---------------------------------------------------------------- to_dict

def _location_dict(x):
    return {"row": x.row, "column": x.column, "pointer": x.pointer,
            "start": x.start, "end": x.end, "page": x.page}


def _evidence_dict(x):
    return {"source_id": x.source_id, "location": _location_dict(x.location),
            "quote": x.quote, "confidence": x.confidence}


def _field_dict(x):
    return {"name": x.name, "type": x.type, "nullable": x.nullable,
            "description": x.description,
            "accepted_values": None if x.accepted_values is None else list(x.accepted_values)}


def _entity_type_dict(x):
    return {"name": x.name, "description": x.description,
            "primary_key": list(x.primary_key),
            "fields": [_field_dict(f) for f in x.fields],
            "source_ids": list(x.source_ids)}


def _relationship_dict(x):
    return {"name": x.name, "from_entity": x.from_entity,
            "from_fields": list(x.from_fields), "to_entity": x.to_entity,
            "to_fields": list(x.to_fields), "nullable": x.nullable}


def _fact_dict(x):
    return {"kind": x.kind, "entity_type": x.entity_type,
            "entity_name": x.entity_name, "attribute": x.attribute,
            "value": x.value, "value_type": x.value_type,
            "target_type": x.target_type, "target_name": x.target_name,
            "relation": x.relation, "evidence": _evidence_dict(x.evidence)}


def _source_dict(x):
    return {"source_id": x.source_id, "kind": x.kind, "path": x.path,
            "content_hash": x.content_hash, "media_type": x.media_type,
            "meta": dict(x.meta)}


def _chunk_dict(x):
    return {"source_id": x.source_id, "index": x.index, "start": x.start,
            "end": x.end, "text": x.text, "page": x.page}


def _model_dict(x):
    return {"entity_types": [_entity_type_dict(e) for e in x.entity_types],
            "relationships": [_relationship_dict(r) for r in x.relationships]}


_TO_DICT = {
    Source: _source_dict,
    Location: _location_dict,
    Chunk: _chunk_dict,
    Evidence: _evidence_dict,
    Fact: _fact_dict,
    Field: _field_dict,
    Relationship: _relationship_dict,
    EntityType: _entity_type_dict,
    LogicalModel: _model_dict,
}


def to_dict(obj):
    return _TO_DICT[type(obj)](obj)


# ---------------------------------------------------------------- checks

def _fail(name, what):
    raise RecordFormatError(f"key '{name}': {what}")


def _req(d, key, prefix):
    if key not in d:
        _fail(prefix + key, "missing required key")
    return d[key]


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v, name):
    if not isinstance(v, str):
        _fail(name, "expected a string")
    return v


def _opt_str(v, name):
    if v is not None and not isinstance(v, str):
        _fail(name, "expected a string or null")
    return v


def _int(v, name):
    if not _is_int(v):
        _fail(name, "expected an integer")
    return v


def _opt_int(v, name):
    if v is not None and not _is_int(v):
        _fail(name, "expected an integer or null")
    return v


def _num(v, name):
    if not (_is_int(v) or isinstance(v, float)):
        _fail(name, "expected a number")
    return v


def _bool(v, name):
    if not isinstance(v, bool):
        _fail(name, "expected a boolean")
    return v


def _opt_bool(v, name):
    if v is not None and not isinstance(v, bool):
        _fail(name, "expected a boolean or null")
    return v


def _obj(v, name):
    if not isinstance(v, dict):
        _fail(name, "expected an object")
    return v


def _list(v, name):
    if not isinstance(v, list):
        _fail(name, "expected a list")
    return v


def _str_list(v, name):
    _list(v, name)
    for item in v:
        _str(item, name)
    return list(v)


def _opt_str_list(v, name):
    if v is None:
        return None
    return _str_list(v, name)


def _scalar(v, name):
    if v is not None and not isinstance(v, (str, int, float, bool)):
        _fail(name, "expected a JSON scalar")
    return v


def _in_set(v, allowed, name):
    if v not in allowed:
        _fail(name, f"value {v!r} not one of {', '.join(allowed)}")
    return v


# ---------------------------------------------------------------- from_dict

def _location_from_dict(d, prefix):
    p = prefix
    return Location(
        row=_opt_int(d.get("row"), p + "row"),
        column=_opt_str(d.get("column"), p + "column"),
        pointer=_opt_str(d.get("pointer"), p + "pointer"),
        start=_opt_int(d.get("start"), p + "start"),
        end=_opt_int(d.get("end"), p + "end"),
        page=_opt_int(d.get("page"), p + "page"),
    )


def _evidence_from_dict(d, prefix):
    p = prefix
    source_id = _str(_req(d, "source_id", p), p + "source_id")
    loc = _obj(_req(d, "location", p), p + "location")
    location = _location_from_dict(loc, p + "location.")
    quote = _str(_req(d, "quote", p), p + "quote")
    confidence = _num(d.get("confidence", 1.0), p + "confidence")
    return Evidence(source_id=source_id, location=location, quote=quote,
                    confidence=confidence)


def _field_from_dict(d, prefix):
    p = prefix
    name = _str(_req(d, "name", p), p + "name")
    type_ = _str(_req(d, "type", p), p + "type")
    nullable = _bool(d.get("nullable", True), p + "nullable")
    description = _opt_str(d.get("description"), p + "description")
    accepted = _opt_str_list(d.get("accepted_values"), p + "accepted_values")
    return Field(name=name, type=type_, nullable=nullable,
                 description=description, accepted_values=accepted)


def _entity_type_from_dict(d, prefix):
    p = prefix
    name = _str(_req(d, "name", p), p + "name")
    description = _opt_str(d.get("description"), p + "description")
    primary_key = _str_list(d.get("primary_key", []), p + "primary_key")
    fields = [
        _field_from_dict(_obj(f, p + "fields"), p + "fields.")
        for f in _list(d.get("fields", []), p + "fields")
    ]
    source_ids = _str_list(d.get("source_ids", []), p + "source_ids")
    return EntityType(name=name, description=description,
                      primary_key=primary_key, fields=fields,
                      source_ids=source_ids)


def _relationship_from_dict(d, prefix):
    p = prefix
    name = _str(_req(d, "name", p), p + "name")
    from_entity = _str(_req(d, "from_entity", p), p + "from_entity")
    from_fields = _str_list(_req(d, "from_fields", p), p + "from_fields")
    to_entity = _str(_req(d, "to_entity", p), p + "to_entity")
    to_fields = _str_list(_req(d, "to_fields", p), p + "to_fields")
    nullable = _opt_bool(d.get("nullable"), p + "nullable")
    return Relationship(name=name, from_entity=from_entity,
                        from_fields=from_fields, to_entity=to_entity,
                        to_fields=to_fields, nullable=nullable)


def source_from_dict(d):
    source_id = _str(_req(d, "source_id", ""), "source_id")
    kind = _in_set(_str(_req(d, "kind", ""), "kind"), SOURCE_KINDS, "kind")
    path = _opt_str(d.get("path"), "path")
    content_hash = _str(_req(d, "content_hash", ""), "content_hash")
    media_type = _opt_str(d.get("media_type"), "media_type")
    meta = dict(_obj(d.get("meta", {}), "meta"))
    return Source(source_id=source_id, kind=kind, path=path,
                  content_hash=content_hash, media_type=media_type, meta=meta)


def chunk_from_dict(d):
    source_id = _str(_req(d, "source_id", ""), "source_id")
    index = _int(_req(d, "index", ""), "index")
    start = _int(_req(d, "start", ""), "start")
    end = _int(_req(d, "end", ""), "end")
    text = _str(_req(d, "text", ""), "text")
    page = _opt_int(d.get("page"), "page")
    return Chunk(source_id=source_id, index=index, start=start, end=end,
                 text=text, page=page)


def fact_from_dict(d):
    kind = _in_set(_str(_req(d, "kind", ""), "kind"), FACT_KINDS, "kind")
    entity_type = _str(_req(d, "entity_type", ""), "entity_type")
    entity_name = _str(_req(d, "entity_name", ""), "entity_name")
    attribute = _opt_str(d.get("attribute"), "attribute")
    value = _scalar(d.get("value"), "value")
    value_type = d.get("value_type")
    if value_type is not None:
        _in_set(_str(value_type, "value_type"), VALUE_TYPES, "value_type")
    target_type = _opt_str(d.get("target_type"), "target_type")
    target_name = _opt_str(d.get("target_name"), "target_name")
    relation = _opt_str(d.get("relation"), "relation")
    ev = _obj(_req(d, "evidence", ""), "evidence")
    evidence = _evidence_from_dict(ev, "evidence.")
    return Fact(kind=kind, entity_type=entity_type, entity_name=entity_name,
                attribute=attribute, value=value, value_type=value_type,
                target_type=target_type, target_name=target_name,
                relation=relation, evidence=evidence)


def model_from_dict(d):
    entity_types = [
        _entity_type_from_dict(_obj(e, "entity_types"), "entity_types.")
        for e in _list(d.get("entity_types", []), "entity_types")
    ]
    relationships = [
        _relationship_from_dict(_obj(r, "relationships"), "relationships.")
        for r in _list(d.get("relationships", []), "relationships")
    ]
    return LogicalModel(entity_types=entity_types, relationships=relationships)


# ---------------------------------------------------------------- fact id / files

def fact_id(f):
    d = to_dict(f)
    del d["evidence"]["confidence"]
    text = json.dumps(d, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def write_facts(facts, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(to_dict(fact), ensure_ascii=False) + "\n" for fact in facts
    )
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def read_facts(path):
    facts = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        for n, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                facts.append(fact_from_dict(json.loads(line)))
            except RecordFormatError as exc:
                raise RecordFormatError(f"line {n}: {exc}") from exc
    return facts
