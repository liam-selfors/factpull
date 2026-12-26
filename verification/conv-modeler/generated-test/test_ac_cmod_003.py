# hotdocs-criterion: sha256:c212751ae2a39206795b384413c3f5098bfdcda6f7a22b9a371b06473baa23f5
import dataclasses
import importlib.util
import sys
import types
from pathlib import Path
from typing import Optional

import conv_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    try:
        for p in Path(conv_modeler.__file__).resolve().parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
    except Exception:
        pass
    return dirs


def _find_dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


@dataclasses.dataclass
class _Location:
    row: Optional[int] = None
    column: Optional[str] = None
    pointer: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    page: Optional[int] = None


@dataclasses.dataclass
class _Evidence:
    source_id: str = ""
    location: object = None
    quote: str = ""
    confidence: float = 1.0


@dataclasses.dataclass
class _Fact:
    kind: str = ""
    entity_type: str = ""
    entity_name: str = ""
    attribute: Optional[str] = None
    value: object = None
    value_type: Optional[str] = None
    target_type: Optional[str] = None
    target_name: Optional[str] = None
    relation: Optional[str] = None
    evidence: object = None


_CACHE = {}


def _records():
    if "rec" in _CACHE:
        return _CACHE["rec"]
    path = _find_dep_path("fp-records")
    rec = None
    if path is not None:
        existing = sys.modules.get("fp_records")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    rec = existing
            except OSError:
                rec = None
        if rec is None:
            rec = load_module(str(path), "fp_records")
    if rec is None:
        rec = types.SimpleNamespace(Location=_Location, Evidence=_Evidence, Fact=_Fact)
    _CACHE["rec"] = rec
    return rec


def _conversation():
    ada = types.SimpleNamespace(
        participant_id="ada@x", display_name="Ada Lovelace", email="ada@x", handle=None
    )
    m1 = types.SimpleNamespace(
        message_id="m1", sender="ada@x", sent_at="2025-03-01T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 1", text="Fred owns the plan, due June 1.",
    )
    m2 = types.SimpleNamespace(
        message_id="m2", sender="bo@x", sent_at=None,
        start_seconds=1.5, end_seconds=3.0, reply_to="m1",
        location="message 2", text="OK",
    )
    return types.SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def _evidence(quote, start=None, end=None):
    rec = _records()
    if start is None:
        start = 0
    if end is None:
        end = len(quote)
    return rec.Evidence(
        source_id="sources/q.mbox",
        location=rec.Location(start=start, end=end),
        quote=quote,
        confidence=0.9,
    )


def _facts(message_id, f1_start=None, f1_end=None):
    rec = _records()
    f1 = rec.Fact(
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
        evidence=_evidence("Fred owns the plan", f1_start, f1_end),
    )
    f2 = rec.Fact(
        kind="attribute", entity_type="action_item", entity_name="prepare plan",
        attribute="Due Date", value="June 1", value_type="date",
        evidence=_evidence("due June 1"),
    )
    f3 = rec.Fact(
        kind="relationship", entity_type="action_item", entity_name="Prepare plan",
        relation="owned_by", target_type="person", target_name="Ada Lovelace",
        evidence=_evidence("Fred owns"),
    )
    f4 = rec.Fact(
        kind="entity", entity_type="person", entity_name="Fred",
        evidence=_evidence("Fred"),
    )
    return [(f1, message_id), (f2, message_id), (f3, message_id), (f4, message_id)]


def _row_tuple(row):
    return (
        field(row, "entity"),
        field(row, "entity_key"),
        field(row, "field"),
        field(row, "source_id"),
        field(row, "location"),
        field(row, "quote"),
        field(row, "confidence"),
    )


def _action_item_provenance(result):
    _model, batches = result
    matching = [b for b in batches if field(b, "entity") == "action_item"]
    assert len(matching) == 1
    return [_row_tuple(r) for r in list(field(matching[0], "provenance"))]


def test_action_item_provenance_with_message():
    result = conv_modeler.model_conversations([_conversation()], _facts("m1"))
    rows = _action_item_provenance(result)
    assert rows == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_action_item_provenance_without_message_uses_chars():
    result = conv_modeler.model_conversations([_conversation()], _facts(None, 4, 22))
    rows = _action_item_provenance(result)
    assert rows
    assert rows[0][4] == "chars 4-22"